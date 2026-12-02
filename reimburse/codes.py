"""MUES cheque requisition codes (from mues.slab.com, copied 2026-11-30).

Update this file if MUES changes its lists.
"""

# Student group activity code for MetRocketry; goes in every summary row.
ACTIVITY_CODE = "SA52"

# (code, description, category). Expense codes first, revenue codes last.
ACCOUNT_CODES: list[tuple[str, str, str]] = [
    ("8423", "Promotion:General", "Advertising"),
    ("7758", "Meal Expense", "Food & Meals"),
    ("7666", "Duty", "Freight"),
    ("7667", "Freight", "Freight"),
    ("8610", "Rental: Space", "Lease"),
    ("8104", "Repairs & Minor Maintenance", "Maintenance"),
    ("7054", "Health & Safety", "Misc"),
    ("7186", "Photocopying", "Photocopy"),
    ("7251", "Courier Services", "Postage / Courier"),
    ("7255", "Postage", "Postage / Courier"),
    ("7258", "Postage:International", "Postage / Courier"),
    ("7180", "Print Brochure/Posters/Flyers", "Printing"),
    ("7165", "Print Forms/Letterhead", "Printing"),
    ("7162", "Print Publications", "Printing"),
    ("7360", "Prof Services:Other", "Professional Services"),
    ("7053", "Professional Membership Dues", "Professional Membership"),
    ("7055", "Training expenses", "Professional Services"),
    ("7056", "Event Expenses", "Program Activity Exp"),
    ("7065", "Program Activity Expense", "Program Activity Exp"),
    ("7051", "Book/Pamphlet", "Publication / Subscription"),
    ("7050", "Publication/Subscription", "Publication / Subscription"),
    ("7021", "Research Support", "Research Support"),
    ("7401", "Security", "Security"),
    ("7471", "Team Expenses: Entry Fee", "Service Fee"),
    ("7040", "Stationery", "Stationery"),
    ("8185", "Moving & Storage Expenses", "Storage"),
    ("7066", "Supplies Student/Materials", "Supplies"),
    ("7068", "Supplies Teaching/Materials", "Supplies"),
    ("7092", "Supplies:Building Materials", "Supplies"),
    ("7070", "Operations Supplies", "Supplies"),
    ("7104", "Supplies:Cleaning", "Supplies"),
    ("7077", "Supplies:Computer", "Supplies"),
    ("7096", "Supplies:Electrical", "Supplies"),
    ("7110", "Supplies:Food Expense", "Supplies"),
    ("7071", "Supplies:Paper", "Supplies"),
    ("7072", "Supplies:Safety", "Supplies"),
    ("7073", "Supplies:Signage", "Supplies"),
    ("7076", "Supplies:Sound/Light", "Supplies"),
    ("7090", "Supplies:Tools", "Supplies"),
    ("7108", "Supplies:Linen/Uniforms", "Supplies"),
    ("7091", "Supplies:Workshop/Lab", "Supplies"),
    ("7748", "Accomodation: Canada", "Travel"),
    ("7752", "Accomodation: International", "Travel"),
    ("7734", "Airfare:Canada", "Travel"),
    ("7742", "Airfare:International", "Travel"),
    ("7772", "Conference/Workshop Registration", "Travel"),
    ("7776", "Local Transportation", "Travel"),
    ("7763", "Parking", "Travel"),
    ("7778", "Taxi Expense", "Travel"),
    ("7731", "Travel Expense", "Travel"),
    ("7764", "Travel:Car Rental/Insurance", "Travel"),
    ("8276", "Utility: Other", "Utility"),
    ("8051", "Software:Non Capital<$5000", "Software"),
    ("8062", "Furniture:Non Capital<$5000", "Furniture"),
    ("5903", "Cash Sales:Food", "Revenue"),
    ("5349", "Fund Raising:Ticket Sales", "Revenue"),
    ("5249", "Miscellaneous Fee", "Revenue"),
    ("5476", "Printing Sales", "Revenue"),
    ("5485", "Conf/Workshop/Course Fee", "Revenue"),
    ("5486", "Advertising Sales", "Revenue"),
    ("5493", "Ticket Sales", "Revenue"),
]


def account_label(code: str) -> str:
    """'7066 - Supplies Student/Materials (Supplies)' for dropdowns."""
    for c, desc, cat in ACCOUNT_CODES:
        if c == code:
            return f"{c} - {desc} ({cat})"
    return code


def code_from_label(label: str) -> str:
    return label.split(" - ", 1)[0].strip()
