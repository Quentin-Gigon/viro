import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('site_release', ROOT / 'site' / 'release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class SiteReleaseTest(unittest.TestCase):
    def test_page_offers_the_given_version(self):
        html = release.stamp((ROOT / 'site' / 'index.html').read_text(encoding='utf-8'), '9.8.7')
        self.assertEqual(html.count('<span data-version>9.8.7</span>'), 2)
        self.assertIn('releases/latest/download/Viro-9.8.7-mac.dmg"', html)

    def test_refuses_what_is_not_a_version(self):
        for bad in ('', 'landscapes-1', 'v0.4.0', '0.4.0"><script>'):
            with self.assertRaises(ValueError):
                release.stamp('<span data-version></span>', bad)


if __name__ == '__main__':
    unittest.main()
