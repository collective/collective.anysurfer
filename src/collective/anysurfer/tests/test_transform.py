from collective.anysurfer.testing import COLLECTIVE_ANYSURFER_INTEGRATION_TESTING
from collective.anysurfer.transform import AnySurfer
from lxml import etree
from repoze.xmliter.utils import getHTMLSerializer

import unittest

FULL_PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">
<title>Été &mdash; Plone</title>
<script>if (a < b && c) { x = "<p>é</p>"; }</script></head>
<body><ul class="navTree"></ul>
<p>&eacute;tude&nbsp;&amp; th&#233;<br>fin</p>
<div replacetag="h2">Titre</div>
<img src="a.png">
<i class="icon"></i></body></html>"""

FULL_PAGE_TRANSFORMED = """<!DOCTYPE html>
<html lang="fr"><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">
<title>Été — Plone</title>
<script>if (a < b && c) { x = "<p>é</p>"; }</script></head>
<body>
<p>étude\xa0&amp; thé<br>fin</p>
<h2>Titre</h2>
<img src="a.png" alt="">
<i class="icon"></i></body></html>"""

IDENTITY_XSLT = """
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:output method="html" encoding="utf-8" indent="no"/>
  <xsl:template match="@*|node()">
    <xsl:copy><xsl:apply-templates select="@*|node()"/></xsl:copy>
  </xsl:template>
</xsl:stylesheet>
"""


class TestTransform(unittest.TestCase):

    layer = COLLECTIVE_ANYSURFER_INTEGRATION_TESTING

    def setUp(self):
        self.request = self.layer["request"]
        self.request.response.setHeader("Content-Type", "text/html; charset=utf-8")
        self.transform = AnySurfer(None, self.request)

    def assertBody(self, body, expected):
        result = self.transform.transformUnicode(body, "utf-8")
        self.assertEqual(str(result), f"<html><body>{expected}</body></html>")

    def assertUnchanged(self, body, encoding):
        """The publisher only leaves the response alone if it gets back the
        same object. Otherwise it decodes the body as UTF-8, which can fail.
        """
        chunks = [body]
        text = body.decode(encoding)
        self.assertIs(self.transform.transformIterable(chunks, encoding), chunks)
        self.assertIs(self.transform.transformBytes(body, encoding), body)
        self.assertIs(self.transform.transformUnicode(text, encoding), text)

    def test_remove_empty_lists(self):
        self.assertBody(
            '<div>a<ul class="navTree"></ul>b<b>c</b>d<ul></ul>e</div>',
            "<div>ab<b>c</b>de</div>",
        )
        self.assertBody("<ul><li>a</li></ul>", "<ul><li>a</li></ul>")

    def test_fill_required_titles(self):
        self.assertBody(
            '<p><span class="a required" title="Requis"><b>x</b>y</span> after</p>',
            '<p><span class="a required" title="Requis"> (Requis)</span> after</p>',
        )
        for body in (
            '<span class="not-required" title="Requis">x</span>',
            '<span class="required" title="Other">x</span>',
            '<span class="required">x</span>',
        ):
            self.assertBody(body, body)

    def test_assemble_required_labels(self):
        self.assertBody(
            '<div><label for="a">A</label> <i>i</i> '
            '<span class="fieldRequired">(R)</span> after</div>',
            '<div><label for="a">A<span class="fieldRequired">(R)</span></label>'
            " <i>i</i>  after</div>",
        )
        for body in (
            '<label>A</label><span class="fieldRequired">(R)</span>',
            '<label for="a">A</label><span class="other">(R)</span>',
            '<label for="a">A</label><label>B</label>'
            '<span class="fieldRequired">(R)</span>',
            '<label for="a">A</label>',
        ):
            self.assertBody(body, body)

    def test_replace_tags(self):
        self.assertBody(
            '<div class="a" replacetag="h2">x<b>y</b></div>after',
            '<h2 class="a">x<b>y</b></h2>after',
        )

    def test_replace_tags_invalid_name(self):
        # An exception here would discard the work of all the transforms
        for name in ("", "bad tag"):
            self.assertBody(
                f'<div replacetag="{name}">x</div><img src="a">',
                '<div>x</div><img src="a" alt="">',
            )

    def test_change_news_images_alt(self):
        self.assertBody(
            '<img class="a newsImage" alt="x"><img class="newsImages" alt="x">',
            '<img class="a newsImage" alt="Illustration de l\'actualité - '
            'cliquer pour agrandir"><img class="newsImages" alt="x">',
        )

    def test_add_alt_on_all_images(self):
        self.assertBody(
            '<img src="a"><img src="b" alt="b">',
            '<img src="a" alt=""><img src="b" alt="b">',
        )

    def test_full_page(self):
        data = FULL_PAGE.encode()
        for result in (
            self.transform.transformUnicode(FULL_PAGE, "utf-8"),
            self.transform.transformBytes(data, "utf-8"),
            self.transform.transformIterable([data], "utf-8"),
            self.transform.transformIterable(iter([data[:200], data[200:]]), "utf-8"),
        ):
            self.assertEqual(str(result), FULL_PAGE_TRANSFORMED)
            # What the publisher does with an iterable
            self.assertEqual(b"".join(result).decode(), FULL_PAGE_TRANSFORMED)

    def test_other_encoding(self):
        result = self.transform.transformBytes(
            "<p>é</p>".encode("iso-8859-1"), "iso-8859-1"
        )
        self.assertEqual(str(result), "<html><body><p>é</p></body></html>")

    def test_reuse_serializer(self):
        serializer = getHTMLSerializer([FULL_PAGE], encoding="utf-8")
        tree = serializer.tree
        result = self.transform.transformIterable(serializer, "utf-8")
        self.assertIs(result, serializer)
        self.assertIs(result.tree, tree)
        self.assertIn('<img src="a.png" alt="">', str(result))

    def test_reuse_theming_result(self):
        serializer = getHTMLSerializer([FULL_PAGE], encoding="utf-8")
        serializer.tree = etree.XSLT(etree.XML(IDENTITY_XSLT))(serializer.tree)
        result = self.transform.transformIterable(serializer, "utf-8")
        self.assertIs(result, serializer)
        for page in (str(result), bytes(result).decode()):
            self.assertIn('<img src="a.png" alt="">', page)
            self.assertIn("<h2>Titre</h2>", page)
            self.assertNotIn("navTree", page)

    def test_nothing_to_parse(self):
        for body in (b"", b" \n", b"<!-- comment -->"):
            result = self.transform.transformIterable(iter([body]), "utf-8")
            self.assertEqual(result, [body])
            self.assertUnchanged(body, "utf-8")

    def test_unknown_encoding(self):
        self.assertUnchanged("<p>é</p>".encode("latin-1"), "latin-1")

    def test_not_html(self):
        self.request.response.setHeader("Content-Type", "application/json")
        self.assertUnchanged(b"<img>", "utf-8")
