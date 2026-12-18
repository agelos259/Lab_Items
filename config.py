"""
Shared constants for the Lab Inventory app.
"""

CATEGORIES = [
    "Capital Equipment",
    "Electronics/Sensors",
    "IT/Computing",
    "Tools/Hardware",
    "Consumables",
]

CONDITIONS       = ["Available", "In Use", "Broken", "Needs Repair"]
PROJECT_STATUSES = ["Active", "Completed"]

# Maps Excel Greek column headers → internal field names
EXCEL_COL_MAP = {
    "A/A":                              "row_num",
    "ΕΙΔΟΣ":                            "excel_category",
    "ΥΠΟΚΑΤΗΓΟΡΙΑ":                     "excel_subcategory",
    "ΠΟΣΟΤΗΤΑ":                         "quantity",
    "Α/Α":                              "row_num",
    "ΠΑΡΑΛΑΒΗ":                         "received",
    "TIMH TEMAXIOY ΧΩΡΙΣ ΦΠΑ":          "unit_price_ex_vat",
    "TIMH TEMAXIOY ΜΕ ΦΠΑ":             "unit_price_inc_vat",
    "ΜΟΝΤΕΛΟ":                          "item_name",
    "ΤΕΜΑΧΙΑ":                          "quantity",
    "S/N":                              "manufacturer_sn",
    "ΤΙΜΗ ΤΕΜΑΧΙΟΥ ΧΩΡΙΣ ΦΠΑ":        "unit_price_ex_vat",
    "ΤΙΜΗ ΤΕΜΑΧΙΟΥ ΜΕ ΦΠΑ":           "unit_price_inc_vat",
    "ΤΙΜΗ ΠΟΣΟΤΗΤΑΣ ΧΩΡΙΣ ΦΠΑ":       "total_price_ex_vat",
    "ΤΙΜΗ ΠΟΣΟΤΗΤΑΣ ΜΕ ΦΠΑ":          "total_price_inc_vat",
    "ΠΑΡΑΛΑΒΗ (ΝΑΙ/ ΟΧΙ)":            "received",
    "ΠΑΡΑΛΑΒΗ (ΝΑΙ/ΟΧΙ)":             "received",
    "ΤΟΠΟΘΕΣΙΑ":                        "location_name",
}

