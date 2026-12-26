"""Checks how scripts/traces_details.py reads the organic certificates: each one only once (a PDF takes a third of a second,
there are 1,300), and every product in it.

Run: python3 -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import traces_details as td  # noqa: E402

MED = {"products": [{"name": "Med kvetový", "tags": []}], "premises": []}


class ReadOnceTest(unittest.TestCase):
    """Which certificates have to be read."""

    def details(self, refs, known, on_disk):
        """Read made-up certificates; returns the result and which ones were really read."""
        read = []
        return td.collect(refs, known, lambda ref: ref in on_disk, lambda ref: read.append(ref) or MED), read

    def test_only_new_certificates_are_read(self):
        """A certificate's PDF never changes: a new version gets a new number."""
        out, read = self.details(["A", "B"], {"A": {"products": [], "premises": []}}, {"A", "B"})
        self.assertEqual(read, ["B"])
        self.assertEqual(out, {"A": {"products": [], "premises": []}, "B": MED})

    def test_certificates_no_longer_in_the_register_go(self):
        """The result holds what the register holds today."""
        self.assertEqual(self.details(["B"], {"A": MED, "B": MED}, {"A", "B"}), ({"B": MED}, []))

    def test_a_failed_one_is_read_again_and_a_missing_one_is_left_out(self):
        """A download may have been cut off last time."""
        out, read = self.details(["A", "C"], {"A": {"products": [], "premises": [], "error": "x"}}, {"A"})
        self.assertEqual((read, out), (["A"], {"A": MED}))


HEADING = ("II.1 Directory of products\nName of the product Combined nomenclature (CN) code as referred to in Council \n"
           "Regulation (EEC) No 2658/87 for products within the scope of \nRegulation (EU) 2018/848\n")
NEXT_PAGE = ("Certificate pursuant to Article 35(1) of Regulation (EU) 2018/848 on organic production\nhttps://example.org/A.pdf 2 /\n4\n"
             "Part II: Specific optional elements\nISSUED\n")


class ProductsTest(unittest.TestCase):
    """The table of products in a certificate."""

    def names(self, text):
        """Only the names."""
        return [p["name"] for p in td.parse_products(text + "II.2 Quantity of products")]

    def test_the_first_product_on_every_page_counts(self):
        """The table repeats its heading on each page; the product after it used to disappear."""
        self.assertEqual(self.names(HEADING + "Ovčí syr Organic\nBryndza \nOrganic\n" + NEXT_PAGE + HEADING + "Žinčica Organic\nMed Organic\n"),
                         ["Ovčí syr", "Bryndza", "Žinčica", "Med"])

    def test_a_page_without_products_adds_nothing(self):
        """The section can end with the top of an empty page."""
        self.assertEqual(self.names(HEADING + "Ovčí syr Organic\n" + NEXT_PAGE), ["Ovčí syr"])

    def test_marks_of_the_control_body_are_not_part_of_the_name(self):
        """"BIO" is already the badge; one control body writes "S_BIO"."""
        self.assertEqual(self.names(HEADING + "BIO Hovädzí výrez Organic\nS_BIO Hovädzí výrez Organic\n"), ["Hovädzí výrez", "Hovädzí výrez"])


class PremisesTest(unittest.TestCase):
    """The table of places where a producer works."""

    def test_the_top_of_a_page_is_not_part_of_the_name(self):
        """The first place on the second page used to begin with half a page of English."""
        top = ("II.4 List of premises or units where the activity is performed by the operator or group of operators\nAddress or geolocation Activity "
               "Description of the activity or activities as referred to in point \n5 of part I\n")
        rows = td.parse_premises(top + "Dvor A - Hlavná 1, 935 84 Hokovce Production výroba\n" + NEXT_PAGE + top
                                 + "Dvor B - č. 158, 935 84 Hokovce Production výroba\nII.5 Information")
        self.assertEqual([(r["label"], r["street"], r["postal"], r["city"]) for r in rows],
                         [("Dvor A", "Hlavná 1", "93584", "Hokovce"), ("Dvor B", "č. 158", "93584", "Hokovce")])

    def test_a_row_without_a_name_does_not_spoil_the_next_one(self):
        """"Prša 99, 985 41 Prša" has no name and dash in front, so it ran into the row below."""
        rows = td.parse_premises("II.4 List of premises\nDescription of the activity or activities as referred to in point \n5 of part I\n"
                                 "Prša 99, 985 41 Prša Production výroba\nBuzitka - 985 41 Buzitka Preparation príprava\nII.5 Information")
        self.assertEqual([(r["label"], r["city"]) for r in rows], [("Buzitka", "Buzitka")])


if __name__ == "__main__":
    unittest.main()
