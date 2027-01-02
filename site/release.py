#!/usr/bin/env python3
"""Put the latest GitHub release on the website: its version, and a button that downloads its Mac app.

    python3 site/release.py 0.4.0 site/index.html

The Website workflow runs this on every deploy, and every release starts that workflow, so the page
always offers the newest version. The version written in index.html is only for looking at it locally.
"""
import re
import sys
from pathlib import Path

LATEST = 'https://github.com/Quentin-Gigon/viro/releases/latest'


def stamp(html, version):
    if not re.fullmatch(r'\d+\.\d+(\.\d+)?', version):
        raise ValueError('Use a version like 0.4.0, not ' + repr(version))
    html, versions = re.subn(r'(<span data-version>)[^<]*(</span>)', r'\g<1>' + version + r'\g<2>', html)
    html, links = re.subn(r'(<a [^>]*data-mac-download[^>]*href=")[^"]*(")',
                          r'\g<1>' + LATEST + '/download/Viro-' + version + r'-mac.dmg\g<2>', html)
    if not versions or not links:
        raise ValueError('The page has no place for the version or the download link')
    return html


if __name__ == '__main__':
    page = Path(sys.argv[2])
    page.write_text(stamp(page.read_text(encoding='utf-8'), sys.argv[1]), encoding='utf-8')
