import unittest

from app.validation import ValidationError, clean_name, normalize_phone, validate_person_input


class ValidationTests(unittest.TestCase):
    def test_clean_name_collapses_whitespace(self):
        self.assertEqual(clean_name("  Nguyễn   Văn \t An "), "Nguyễn Văn An")

    def test_normalize_phone_strips_separators(self):
        self.assertEqual(normalize_phone("0912 345 678"), "0912345678")
        self.assertEqual(normalize_phone("0912.345.678"), "0912345678")
        self.assertEqual(normalize_phone("(091) 234-5678"), "0912345678")
        self.assertEqual(normalize_phone("+84 987 654 321"), "+84987654321")

    def test_validate_ok(self):
        self.assertEqual(validate_person_input(" Trần  Thị Bích ", "0912 345 678"), ("Trần Thị Bích", "0912345678"))

    def test_errors(self):
        cases = [
            ("", "0912345678"),
            ("   ", "0912345678"),
            ("A" * 101, "0912345678"),
            ("Nguyễn Văn A", ""),
            ("Nguyễn Văn A", "12345"),
            ("Nguyễn Văn A", "0912345678901234567"),
            ("Nguyễn Văn A", "abcdefgh"),
            ("Nguyễn Văn A", "0912345678a"),
        ]
        for name, phone in cases:
            with self.subTest(name=name, phone=phone):
                with self.assertRaises(ValidationError):
                    validate_person_input(name, phone)


if __name__ == "__main__":
    unittest.main()
