import asyncio
import hashlib
import json
import lxml.html as lh
import os
import re
import trafilatura

from bs4 import BeautifulSoup
from collections import Counter
from string import punctuation
from urllib.parse import urljoin, urlsplit
from urllib3.exceptions import HTTPError

from .http import http
from .llm_analyst import LLMSEOEnhancer
from .searchapi_search import searchapi_presence, searchapi_search_enabled
from .stopwords import ENGLISH_STOP_WORDS
from .webrouter_search import search_presence, webrouter_search_enabled

TOKEN_REGEX = re.compile(r"(?u)\b\w\w+\b")

HEADING_TAGS_XPATHS = {
    "h1": "//h1",
    "h2": "//h2",
    "h3": "//h3",
    "h4": "//h4",
    "h5": "//h5",
    "h6": "//h6",
}

ADDITIONAL_TAGS_XPATHS = {
    "title": "//title/text()",
    "meta_desc": '//meta[@name="description"]/@content',
    "viewport": '//meta[@name="viewport"]/@content',
    "charset": "//meta[@charset]/@charset",
    "canonical": '//link[@rel="canonical"]/@href',
    "alt_href": '//link[@rel="alternate"]/@href',
    "alt_hreflang": '//link[@rel="alternate"]/@hreflang',
    "og_title": '//meta[@property="og:title"]/@content',
    "og_desc": '//meta[@property="og:description"]/@content',
    "og_url": '//meta[@property="og:url"]/@content',
    "og_image": '//meta[@property="og:image"]/@content',
}

IMAGE_EXTENSIONS = set(
    [
        ".img",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".svg",
        ".webp",
        ".avif",
    ]
)


class Page:
    """
    Container for each page and the core analyzer.
    """

    def __init__(
        self,
        url="",
        base_domain="",
        analyze_headings=False,
        analyze_extra_tags=False,
        encoding="utf-8",
        run_llm_analysis=False,
    ):
        """
        Variables go here, *not* outside of __init__
        """

        self.base_domain = urlsplit(base_domain)
        self.parsed_url = urlsplit(url)
        self.url = url
        self.analyze_headings = analyze_headings
        self.analyze_extra_tags = analyze_extra_tags
        self.encoding = encoding
        self.run_llm_analysis = run_llm_analysis
        self.title: str = ""
        self.author: str = ""
        self.description: str = ""
        self.hostname: str = ""
        self.sitename: str
        self.date: str
        self.keywords = {}
        self.warnings = []
        self.translation = bytes.maketrans(
            punctuation.encode(encoding), str(" " * len(punctuation)).encode(encoding)
        )
        self.links = []
        self.total_word_count = 0
        self.wordcount = Counter()
        self.bigrams = Counter()
        self.trigrams = Counter()
        self.stem_to_word = {}
        self.content: str = None
        self.content_hash: str = None
        self.structured_data = []

        if run_llm_analysis:
            self.llm_analysis = {}

        if analyze_headings:
            self.headings = {}

        if analyze_extra_tags:
            self.additional_info = {}

    def as_dict(self):
        """
        Returns a dictionary that can be printed
        """

        context = {
            "url": self.url,
            "title": self.title,
            "description": self.description,
            "author": self.author,
            "hostname": self.hostname,
            "sitename": self.sitename,
            "date": self.date,
            "word_count": self.total_word_count,
            "keywords": self.sort_freq_dist(self.keywords, limit=5),
            "bigrams": self.bigrams,
            "trigrams": self.trigrams,
            "warnings": self.warnings,
            "content_hash": self.content_hash,
            "structured_data": self.structured_data,
        }

        if self.analyze_headings:
            context["headings"] = self.headings

        if self.analyze_extra_tags:
            context["additional_info"] = self.additional_info

        if self.run_llm_analysis:
            context["llm_analysis"] = self.llm_analysis

        return context

    def analyze_heading_tags(self, bs):
        """
        Analyze the heading tags and populate the headings
        """

        try:
            dom = lh.fromstring(str(bs))
        except ValueError as _:
            dom = lh.fromstring(bs.encode(self.encoding))
        for tag, xpath in HEADING_TAGS_XPATHS.items():
            value = [heading.text_content() for heading in dom.xpath(xpath)]
            if value:
                self.headings.update({tag: value})

    def analyze_additional_tags(self, bs):
        """
        Analyze additional tags and populate the additional info
        """

        try:
            dom = lh.fromstring(str(bs))
        except ValueError as _:
            dom = lh.fromstring(bs.encode(self.encoding))
        for tag, xpath in ADDITIONAL_TAGS_XPATHS.items():
            value = dom.xpath(xpath)
            if value:
                self.additional_info.update({tag: value})

    def analyze(self, raw_html=None):
        """
        Analyze the page and populate the warnings list
        """

        if not raw_html:
            valid_prefixes = []

            # only allow http:// https:// and //
            for s in [
                "http://",
                "https://",
                "//",
            ]:
                valid_prefixes.append(self.url.startswith(s))

            if True not in valid_prefixes:
                self.warn(f"{self.url} does not appear to have a valid protocol.")
                return

            if self.url.startswith("//"):
                self.url = f"{self.base_domain.scheme}:{self.url}"

            if self.parsed_url.netloc != self.base_domain.netloc:
                self.warn(f"{self.url} is not part of {self.base_domain.netloc}.")
                return

            try:
                page = http.get(self.url)
            except HTTPError as e:
                self.warn(f"Returned {e}")
                return

            encoding = self.encoding

            if "content-type" in page.headers:
                content_type = page.headers["content-type"]
                if not any(t in content_type for t in ("text/html", "text/plain")):
                    self.warn(f"Can not read {content_type}")
                    return
                if "charset=" in content_type:
                    charset = content_type.split("charset=")[-1].split(";")[0]
                    encoding = charset.strip().strip("\"'") or self.encoding

            try:
                raw_html = page.data.decode(encoding, errors="replace")
            except LookupError:
                self.warn(f"Unknown charset {encoding}, decoding as {self.encoding}")
                raw_html = page.data.decode(self.encoding, errors="replace")

        self.content_hash = hashlib.sha1(raw_html.encode(self.encoding)).hexdigest()

        # Use trafilatura to extract metadata
        metadata = trafilatura.extract_metadata(
            filecontent=raw_html,
            default_url=self.url,
            extensive=True,
        )

        # I want to grab values from this even if they don't exist
        metadata_dict = metadata.as_dict() if metadata else {}

        # Helper function to get value or default to "" if None or 'None'
        def get_meta_value(key):
            value = metadata_dict.get(key)
            return "" if value is None or value == "None" else value

        # Ensure fields are strings, defaulting to "" if None or 'None'
        self.title = get_meta_value("title")
        self.author = get_meta_value("author")
        self.description = get_meta_value("description")
        self.hostname = get_meta_value("hostname")
        self.sitename = get_meta_value("sitename")
        self.date = get_meta_value("date")
        metadata_keywords = get_meta_value("keywords")

        if len(metadata_keywords) > 0:
            self.warn(
                f"Keywords should be avoided as they are a spam indicator and no longer used by Search Engines"
            )

        # use trafulatura to extract the content
        content = trafilatura.extract(
            raw_html,
            include_links=True,
            include_formatting=False,
            include_tables=True,
            include_images=True,
            output_format="json",
        )

        self.content = json.loads(content) if content else None

        # remove comments, they screw with BeautifulSoup
        html_without_comments = re.sub(r"<!--.*?-->", r"", raw_html, flags=re.DOTALL)

        # use BeautifulSoup to parse the more nuanced tags
        soup_lower = BeautifulSoup(html_without_comments.lower(), "html.parser")
        soup_unmodified = BeautifulSoup(html_without_comments, "html.parser")

        # trafilatura returns None when it finds no main content
        self.process_text(self.content["text"] if self.content else "")

        self.analyze_title()
        self.analyze_description()
        self.analyze_og(soup_lower)
        self.analyze_a_tags(soup_unmodified)
        self.analyze_img_tags(soup_lower)
        self.analyze_h1_tags(soup_lower)
        self.analyze_html_lang(soup_lower)
        self.analyze_structured_data(soup_unmodified)

        if self.analyze_headings:
            self.analyze_heading_tags(soup_unmodified)

        if self.analyze_extra_tags:
            self.analyze_additional_tags(soup_unmodified)

        if self.run_llm_analysis:
            self.llm_analysis = self.use_llm_analyzer()

        return True

    def use_llm_analyzer(self):
        """
        Use the LLM analyzer to enhance the SEO analysis
        """

        seo_data = self.content
        presence = None
        if searchapi_search_enabled():
            presence = searchapi_presence(self.url, self.title)
        elif webrouter_search_enabled():
            presence = search_presence(self.url, self.title)
        if presence is not None:
            seo_data = {**(self.content or {}), "search_presence": presence}

        llm_enhancer = LLMSEOEnhancer()
        return asyncio.run(llm_enhancer.enhance_seo_analysis(seo_data))

    def word_list_freq_dist(self, wordlist):
        freq = [wordlist.count(w) for w in wordlist]
        return dict(zip(wordlist, freq))

    def sort_freq_dist(self, freqdist, limit=1):
        aux = [
            (freqdist[key], self.stem_to_word[key])
            for key in freqdist
            if freqdist[key] >= limit
        ]
        aux.sort()
        aux.reverse()
        return aux

    def raw_tokenize(self, rawtext):
        return TOKEN_REGEX.findall(rawtext.lower())

    def tokenize(self, rawtext):
        return [
            word
            for word in TOKEN_REGEX.findall(rawtext.lower())
            if word not in ENGLISH_STOP_WORDS
        ]

    def getngrams(self, D, n=2):
        return zip(*[D[i:] for i in range(n)])

    def process_text(self, page_text):
        tokens = self.tokenize(page_text)
        raw_tokens = self.raw_tokenize(page_text)
        self.total_word_count = len(raw_tokens)

        bigrams = self.getngrams(raw_tokens, 2)

        for ng in bigrams:
            vt = " ".join(ng)
            self.bigrams[vt] += 1

        trigrams = self.getngrams(raw_tokens, 3)

        for ng in trigrams:
            vt = " ".join(ng)
            self.trigrams[vt] += 1

        freq_dist = self.word_list_freq_dist(tokens)

        for word in freq_dist:
            cnt = freq_dist[word]

            if word not in self.stem_to_word:
                self.stem_to_word[word] = word

            if word in self.wordcount:
                self.wordcount[word] += cnt
            else:
                self.wordcount[word] = cnt

            if word in self.keywords:
                self.keywords[word] += cnt
            else:
                self.keywords[word] = cnt

    def analyze_og(self, bs):
        """
        Validate open graph tags
        """
        og_title = bs.findAll("meta", attrs={"property": "og:title"})
        og_description = bs.findAll("meta", attrs={"property": "og:description"})
        og_image = bs.findAll("meta", attrs={"property": "og:image"})

        if len(og_title) == 0:
            self.warn("Missing og:title")

        if len(og_description) == 0:
            self.warn("Missing og:description")

        if len(og_image) == 0:
            self.warn("Missing og:image")

    def analyze_title(self):
        """
        Validate the title
        """

        # getting lazy, create a local variable so save having to
        # type self.x a billion times
        t = self.title

        # calculate the length of the title once
        length = len(t)

        if length == 0:
            self.warn("Missing title tag")
            return
        elif length < 10:
            self.warn("Title tag is too short (less than 10 characters): {0}".format(t))
        elif length > 70:
            self.warn("Title tag is too long (more than 70 characters): {0}".format(t))

    def analyze_description(self):
        """
        Validate the description
        """

        # getting lazy, create a local variable so save having to
        # type self.x a billion times
        d = self.description

        # calculate the length of the description once
        length = len(d)

        if length == 0:
            self.warn("Missing description")
            return
        elif length < 140:
            self.warn(
                "Description is too short (less than 140 characters): {0}".format(d)
            )
        elif length > 255:
            self.warn(
                "Description is too long (more than 255 characters): {0}".format(d)
            )

    def visible_tags(self, element):
        if element.parent.name in ["style", "script", "[document]"]:
            return False

        return True

    def analyze_img_tags(self, bs):
        """
        Verifies that each img has an alt and title
        """
        images = bs.find_all("img")

        for image in images:
            src = ""
            if "src" in image:
                src = image["src"]
            elif "data-src" in image:
                src = image["data-src"]
            else:
                src = image

            if len(image.get("alt", "")) == 0:
                self.warn("Image missing alt tag: {0}".format(src))

    def analyze_h1_tags(self, bs):
        """
        Make sure each page has at least one H1 tag
        """
        htags = bs.find_all("h1")

        if len(htags) == 0:
            self.warn("Each page should have at least one h1 tag")

    def analyze_html_lang(self, bs):
        """
        Make sure the HTML tag has a lang attribute
        """
        html_tag = bs.find("html")
        if html_tag is not None and not html_tag.get("lang"):
            self.warn("Missing lang attribute on <html> tag")

    def analyze_structured_data(self, bs):
        """
        Find JSON-LD structured data and record its schema.org types
        """
        scripts = bs.find_all(
            "script", attrs={"type": re.compile(r"^\s*application/ld\+json", re.I)}
        )

        if len(scripts) == 0:
            self.warn("Missing JSON-LD structured data (schema.org)")
            return

        for script in scripts:
            try:
                data = json.loads(script.string or script.get_text())
            except ValueError as e:
                self.warn(f"Invalid JSON-LD structured data: {e}")
                continue

            for schema_type in self._json_ld_types(data):
                if schema_type not in self.structured_data:
                    self.structured_data.append(schema_type)

    def _json_ld_types(self, data):
        """
        Yield the @type of each top-level JSON-LD object, including @graph entries
        """
        if isinstance(data, list):
            for item in data:
                yield from self._json_ld_types(item)
        elif isinstance(data, dict):
            schema_type = data.get("@type")
            if isinstance(schema_type, str):
                yield schema_type
            elif isinstance(schema_type, list):
                yield from (t for t in schema_type if isinstance(t, str))
            if "@graph" in data:
                yield from self._json_ld_types(data["@graph"])

    def analyze_a_tags(self, bs):
        """
        Add any new links (that we didn't find in the sitemap)
        """
        anchors = bs.find_all("a", href=True)

        for tag in anchors:
            tag_href = tag["href"]
            tag_text = tag.text.lower().strip()

            if len(tag.get("title", "")) == 0:
                self.warn("Anchor missing title tag: {0}".format(tag_href))

            if tag_text in ["click here", "page", "article"]:
                self.warn("Anchor text contains generic text: {0}".format(tag_text))

            if self.base_domain.netloc not in tag_href and ":" in tag_href:
                continue

            modified_url = self.rel_to_abs_url(tag_href)

            url_filename, url_file_extension = os.path.splitext(modified_url)

            # ignore links to images
            if url_file_extension in IMAGE_EXTENSIONS:
                continue

            # remove hash links to all urls
            if "#" in modified_url:
                modified_url = modified_url[: modified_url.rindex("#")]

            self.links.append(modified_url)

    def rel_to_abs_url(self, link):
        if ":" in link:
            return link

        relative_path = link
        domain = self.base_domain.netloc

        if domain[-1] == "/":
            domain = domain[:-1]

        if len(relative_path) > 0 and relative_path[0] == "?":
            if "?" in self.url:
                return f'{self.url[:self.url.index("?")]}{relative_path}'

            return f"{self.url}{relative_path}"

        if len(relative_path) > 0 and relative_path[0] != "/":
            return urljoin(self.url, relative_path)

        return f"{self.base_domain.scheme}://{domain}{relative_path}"

    def warn(self, warning):
        self.warnings.append(warning)
