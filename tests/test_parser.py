import unittest

from tender_parser import extract_status


class ParserTest(unittest.TestCase):
    html = """<table><tr><th>Номер закупки</th><th>Статус</th></tr>
        <tr><td>auc00039248690</td><td>Другой этап</td></tr>
        <tr><td>auc0003924869<br>в ГИАС: 4955216</td>
        <td><span>Подача документов/сведений</span></td></tr></table>"""

    def test_exact_match(self):
        self.assertEqual(extract_status(self.html, "auc0003924869"), "Подача документов/сведений")

    def test_missing_or_duplicate(self):
        for html in ("", self.html.replace("auc0003924869", "other"), self.html * 2):
            with self.assertRaises(ValueError):
                extract_status(html, "auc0003924869")

