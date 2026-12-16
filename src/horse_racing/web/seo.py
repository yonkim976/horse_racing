"""Shared search metadata for desktop and mobile HTML."""

from dataclasses import dataclass

from fastapi import Request

PUBLIC_SITE_ORIGIN = "https://mapilog.xyz"
HOME = PUBLIC_SITE_ORIGIN + "/"
YOUTUBE_CHANNEL = "https://www.youtube.com/channel/UCfqTvLflbPMjGtOhljrM9XA"


def is_presentation_parameter(key: str) -> bool:
    return key == "layout" or key.startswith("utm_") or key in {
        "gclid", "fbclid", "msclkid",
    }


def search_metadata(request: Request, *, private: bool = False) -> dict[str, str]:
    # Tracking and layout variants describe the same public content. Unknown
    # parameters remain excluded, along with search, filters and detail tabs.
    filtered = any(not is_presentation_parameter(key) for key in request.query_params)
    return {
        "robots": "noindex,follow" if private or filtered else "index,follow",
        "canonical": PUBLIC_SITE_ORIGIN + request.url.path,
    }


@dataclass(frozen=True)
class EditorialPage:
    """Facts already present in the public article. Race dates are not publication dates."""

    headline: str
    description: str
    section: str
    section_path: str
    author: str = "마필로그"
    published: str | None = None
    modified: str | None = None
    citation: str | None = None


def structured_data(
    canonical: str, title: str, description: str,
    editorial: EditorialPage | None = None, image: str | None = None,
) -> dict:
    site = {
        "@type": "WebSite", "@id": HOME + "#website", "url": HOME,
        "name": "마필로그", "alternateName": "Mapilog", "inLanguage": "ko",
    }
    page = {
        "@type": "WebPage", "@id": canonical + "#webpage", "url": canonical,
        "name": title, "inLanguage": "ko", "isPartOf": {"@id": site["@id"]},
    }
    graph = [site, page]
    # Keep high-volume race and entity pages lean. Identify the publisher on
    # the homepage and reference the same identity from published articles.
    if canonical != HOME and not editorial:
        return {"@context": "https://schema.org", "@graph": graph}

    publisher = {
        "@type": "Organization", "@id": HOME + "#publisher",
        "name": "마필로그", "alternateName": "Mapilog", "url": HOME,
        "sameAs": [YOUTUBE_CHANNEL],
    }
    graph.append(publisher)
    site["publisher"] = {"@id": publisher["@id"]}
    page["description"] = description
    if editorial:
        author = {"@type": "Organization", "name": editorial.author}
        if editorial.author == publisher["name"]:
            author["@id"] = publisher["@id"]
            author["url"] = HOME
        article = {
            "@type": "Article", "@id": canonical + "#article", "url": canonical,
            "mainEntityOfPage": {"@id": page["@id"]},
            "headline": editorial.headline, "description": editorial.description,
            "articleSection": editorial.section, "inLanguage": "ko",
            "author": author,
            "publisher": {"@id": publisher["@id"]},
        }
        for key, value in (
            ("datePublished", editorial.published), ("dateModified", editorial.modified),
            ("citation", editorial.citation), ("image", image),
        ):
            if value:
                article[key] = value
        trail = {
            "@type": "BreadcrumbList", "@id": canonical + "#breadcrumb",
            "itemListElement": [
                {"@type": "ListItem", "position": i, "name": name, "item": url}
                for i, (name, url) in enumerate((
                    ("마필로그", HOME),
                    (editorial.section, PUBLIC_SITE_ORIGIN + editorial.section_path),
                    (editorial.headline, canonical),
                ), start=1)
            ],
        }
        page["mainEntity"] = {"@id": article["@id"]}
        page["breadcrumb"] = {"@id": trail["@id"]}
        graph.extend((article, trail))
    return {"@context": "https://schema.org", "@graph": graph}
