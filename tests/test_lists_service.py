import unittest

from app.lists.lists_service import ListsService


class ListsServiceResolutionTests(unittest.TestCase):
    def test_display_name_exact_match_has_priority_over_internal_name(self):
        service = ListsService("token")
        service.get_site_lists_by_path = lambda hostname, site_path: {
            "site_id": "site",
            "lists": [
                {
                    "id": "old",
                    "name": "MS_Lists_mockdata",
                    "display_name": "MS_Lists_mockdata2",
                },
                {
                    "id": "new",
                    "name": "MS_Lists_mockdata1",
                    "display_name": "MS_Lists_mockdata",
                },
            ],
        }

        _, selected = service.find_list_by_site_path(
            "example.sharepoint.com",
            "/sites/AI",
            "MS_Lists_mockdata",
        )

        self.assertEqual(selected["id"], "new")


if __name__ == "__main__":
    unittest.main()
