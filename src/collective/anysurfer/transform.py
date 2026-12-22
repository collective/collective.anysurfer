from collective.anysurfer import _
from functools import partial
from lxml import etree
from lxml import html
from plone import api
from plone.transformchain.interfaces import ITransform
from repoze.xmliter.serializer import XMLSerializer
from repoze.xmliter.utils import getXMLSerializer
from zope.component import adapts
from zope.component.hooks import getSite
from zope.i18n import translate
from zope.interface import implementer
from zope.interface import Interface


def has_class(tag, name):
    return name in tag.get("class", "").split()


def detach(tag):
    """Remove a tag from its parent, but keep the text that follows it.

    lxml stores that text on the tag itself (``tail``).
    """
    parent = tag.getparent()
    if tag.tail:
        previous = tag.getprevious()
        if previous is None:
            parent.text = (parent.text or "") + tag.tail
        else:
            previous.tail = (previous.tail or "") + tag.tail
        tag.tail = None
    parent.remove(tag)


def remove_empty_lists(root):
    """
    <ul class="navTree navTreeLevel1"></ul>
    """
    empty_tags = [tag for tag in root.iter("ul") if len(tag) == 0 and not tag.text]
    for tag in empty_tags:
        detach(tag)


def fill_required_titles(root):
    """
      <span class="required" title="Required">\xa0</span>
    -->
      <span class="required" title="Required"> (Required)</span>
    """
    current_lang = api.portal.get_current_language()[:2]
    translated_required = translate(_("Required"), target_language=current_lang)
    required_tags = [
        tag
        for tag in root.iter("span")
        if tag.get("title") == translated_required and has_class(tag, "required")
    ]
    for tag in required_tags:
        del tag[:]
        tag.text = f" ({translated_required})"


def assemble_required_labels(root):
    """
      <label for="message">Message</label>
      <span class="fieldRequired" title="Required">(Required)</span>
    -->
      <label for="message">Message
        <span class="fieldRequired" title="Required">(Required)</span>
      </label>
    """
    labels = [tag for tag in root.iter("label") if "for" in tag.attrib]
    for label in labels:
        next_tag = next(label.itersiblings("label", "span"), None)
        if next_tag is None or next_tag.tag != "span":
            continue
        if has_class(next_tag, "fieldRequired"):
            detach(next_tag)
            label.append(next_tag)


def replace_tags(root):
    """
      <div replacetag="h2">
    -->
      <h2>
    """
    tags = [tag for tag in root.iter("*") if "replacetag" in tag.attrib]
    for tag in tags:
        name = tag.attrib.pop("replacetag")
        try:
            tag.tag = name
        except ValueError:
            # Empty or invalid name: keep the original tag
            pass


def change_news_images_alt(root):
    """
    We may not have the news title as alt
    """
    image_tags = [tag for tag in root.iter("img") if has_class(tag, "newsImage")]
    if not image_tags:
        return
    current_lang = api.portal.get_current_language()[:2]
    translated_news_alt = translate(
        _("News image - click to view full image"),
        target_language=current_lang,
    )
    for tag in image_tags:
        tag.set("alt", translated_news_alt)


def add_alt_on_all_images(root):
    """
    We need to have at alt on every images
    """
    for tag in root.iter("img"):
        if "alt" not in tag.attrib:
            tag.set("alt", "")


def serialize_html(tree, encoding=None, **kwargs):
    """Serialize as UTF-8 by default, like the publisher expects.

    The default of lxml is ASCII with character references, which browsers do
    not decode inside <script> and <style>.
    """
    return html.tostring(
        tree,
        encoding=encoding or "utf-8",
        include_meta_content_type=True,
        **kwargs,
    )


@implementer(ITransform)
class AnySurfer:
    adapts(Interface, Interface)
    order = 9000

    def __init__(self, published, request):
        self.published = published
        self.request = request

    def applyTransform(self):
        site = getSite()
        if not site:
            return False
        responseType = self.request.response.getHeader("content-type") or ""
        if not responseType.startswith("text/html") and not responseType.startswith(
            "text/xhtml"
        ):
            return False
        return True

    def transformBytes(self, result, encoding):
        transformed = self.transformIterable([result], encoding)
        return transformed if isinstance(transformed, XMLSerializer) else result

    def transformUnicode(self, result, encoding):
        transformed = self.transformIterable([result], encoding)
        return transformed if isinstance(transformed, XMLSerializer) else result

    def transformIterable(self, result, encoding):
        if not self.applyTransform():
            return result
        if not isinstance(result, (list, XMLSerializer)):
            # Parsing consumes iterators, and we may have to return the result
            result = list(result)
        try:
            # Reuses the tree if a previous transform (theming) has parsed it
            serializer = getXMLSerializer(
                result,
                parser=partial(html.HTMLParser, default_doctype=False),
                serializer=serialize_html,
                encoding=encoding,
            )
        except (AttributeError, etree.ParseError, LookupError):
            # Nothing to parse (AttributeError with repoze.xmliter < 2), or an
            # encoding that libxml2 does not know
            return result
        root = serializer.tree.getroot()
        if root is None:
            return result
        remove_empty_lists(root)
        fill_required_titles(root)
        assemble_required_labels(root)
        replace_tags(root)
        change_news_images_alt(root)
        add_alt_on_all_images(root)
        return serializer
