from types import SimpleNamespace
import unittest

from fastapi import HTTPException

from app.custom_field_validation import validate_field_value


def make_field(kind: str, required: bool = False, options: list[str] | None = None):
    return SimpleNamespace(name='Тестовое поле', field_type=kind, required=required, options=options or [])


class CustomFieldValidationTest(unittest.TestCase):
    def test_required_rejects_empty(self):
        field = make_field('text', required=True)
        with self.assertRaises(HTTPException) as ctx:
            validate_field_value(field, '')
        self.assertEqual(ctx.exception.status_code, 422)

    def test_optional_empty_returns_none(self):
        self.assertIsNone(validate_field_value(make_field('text', required=False), '   '))

    def test_number_validation(self):
        field = make_field('number')
        self.assertEqual(validate_field_value(field, '42.0'), 42)
        self.assertEqual(validate_field_value(field, 12.5), 12.5)
        with self.assertRaises(HTTPException):
            validate_field_value(field, True)
        with self.assertRaises(HTTPException):
            validate_field_value(field, 'abc')

    def test_date_validation(self):
        field = make_field('date')
        self.assertEqual(validate_field_value(field, '2026-05-10'), '2026-05-10')
        with self.assertRaises(HTTPException):
            validate_field_value(field, '10.05.2026')

    def test_select_validation(self):
        field = make_field('select', options=['А', 'Б'])
        self.assertEqual(validate_field_value(field, 'А'), 'А')
        with self.assertRaises(HTTPException):
            validate_field_value(field, 'В')

    def test_boolean_validation(self):
        field = make_field('boolean')
        self.assertIs(validate_field_value(field, True), True)
        with self.assertRaises(HTTPException):
            validate_field_value(field, 'yes')
