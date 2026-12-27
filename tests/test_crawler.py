from __future__ import annotations

import unittest

from scraper.crawler import GenericCrawler
from scraper.models import CrawlConfig, SiteConfig


class GenericCrawlerTests(unittest.TestCase):
    def test_extracts_document_links_from_html(self) -> None:
        crawler = GenericCrawler(
            SiteConfig(
                site_name="Budget Portal",
                site_code="budget_portal",
                base_url="https://example.gov.in",
                crawl=CrawlConfig(
                    start_urls=["https://example.gov.in/budget"],
                    document_link_selectors=["a[href]"],
                    allowed_extensions=(".pdf", ".xlsx"),
                ),
            )
        )

        html = """
        <html>
            <head><title>Budget Documents</title></head>
            <body>
                <a href="/files/budget-2025.pdf">Budget 2025</a>
                <a href="https://example.gov.in/files/annex.xlsx">Annexure</a>
                <a href="/news.html">News</a>
            </body>
        </html>
        """

        documents = crawler.extract_documents_from_html(
            html,
            source_url="https://example.gov.in/budget",
        )

        self.assertEqual(len(documents), 2)
        self.assertEqual(documents[0].source_page_title, "Budget Documents")
        self.assertTrue(documents[0].url.endswith(".pdf"))
        self.assertTrue(documents[1].url.endswith(".xlsx"))
        pages = crawler.extract_internal_page_urls(
            html + '<a href="/extra.zip">Zip</a><a download href="/export">Export</a>',
            source_url="https://example.gov.in/budget",
        )
        self.assertEqual(pages, ["https://example.gov.in/news.html"])


if __name__ == "__main__":
    unittest.main()
