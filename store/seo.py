from django.contrib.sitemaps import Sitemap
from django.http import HttpResponse
from django.urls import reverse

from store.models import Product


class PublicPagesSitemap(Sitemap):
    protocol = "https"
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        return (
            "home",
            "faq",
            "policy",
            "cancellation_policy",
            "terms",
            "rewards_club_rules",
        )

    def location(self, item):
        return reverse(item)


class ActiveProductsSitemap(Sitemap):
    protocol = "https"
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return Product.objects.filter(is_active=True).order_by("id")

    def location(self, item):
        return reverse("product_detail", args=[item.pk])


sitemaps = {
    "pages": PublicPagesSitemap,
    "products": ActiveProductsSitemap,
}


def robots_txt(request):
    content = """User-agent: *
Allow: /
Disallow: /admin/

Sitemap: https://glowcart.co.in/sitemap.xml
"""
    return HttpResponse(content, content_type="text/plain; charset=utf-8")
