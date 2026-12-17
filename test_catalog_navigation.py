#!/usr/bin/env python3
"""Regression tests for link navigation from embedded static Space pages."""
import unittest
from sync_catalog import external_links,render
from html.parser import HTMLParser
class Links(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":self.links.append(dict(attrs))
def links(s):
    p=Links();p.feed(s);return p.links
class Navigation(unittest.TestCase):
    def test_external(self):
        s='<a class="brand" href="https://huggingface.co/TAVANA-Lab">Brand</a>\n<a href="https://github.com/TAVANA-Lab/research" target="_top" rel="opener nofollow">Report</a>'
        out=external_links(s)
        for a in links(out):
            self.assertEqual(a["target"],"_blank")
            self.assertTrue({"noopener","noreferrer"}<=set(a["rel"].split()))
            self.assertNotIn("opener",a["rel"].split())
        self.assertEqual(links(out)[0]["class"],"brand")
        self.assertIn("nofollow",links(out)[1]["rel"])
        self.assertEqual(external_links(out),out)
    def test_local(self):
        s='<a href="#research">Research</a><a href="style.html">Local</a>'
        self.assertEqual(external_links(s),s)
    def test_escaped_attributes(self):
        s='<a href="https://example.com/?a=1&amp;b=2" title="a &quot;quote&quot;">x</a>'
        self.assertEqual(links(external_links(s))[0]["href"],"https://example.com/?a=1&b=2")
        self.assertEqual(links(external_links(s))[0]["title"],'a "quote"')
    def test_generated_and_navigation(self):
        r=dict(id="TR-001",version="0.1",title_en="Test",title_fa="آزمون",summary_en="Test",summary_fa="آزمون",url="https://huggingface.co/datasets/TAVANA-Lab/test",report_fa="https://huggingface.co/FA",report_en="https://huggingface.co/EN",github="https://github.com/TAVANA-Lab/research",github_release="https://github.com/TAVANA-Lab/research/releases/tag/test",status="pilot",evidence="E1",license_status="not-granted")
        m={"releases":[r]}
        src='<a href="https://huggingface.co/TAVANA-Lab">Brand</a><a href="#research">Local</a><!-- TAVANA:RELEASES:BEGIN --><!-- TAVANA:RELEASES:END -->'
        out=render(m,src,"html")
        self.assertEqual(out,render(m,out,"html"))
        self.assertEqual(len([a for a in links(out) if a.get("target")=="_blank"]),11)
        self.assertNotIn("target",links(out)[1])
if __name__=="__main__":unittest.main()
