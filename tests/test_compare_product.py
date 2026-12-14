import sys

from src.multimodal.compare import compare_message_with_document
from src.multimodal.fields import extract_fields
from src.multimodal.ocr import OcrPage, OcrWord

failures = []


def check(name, actual, expected):
    status = "PASS" if actual == expected else "FAIL"
    print(f"{status}: {name} (got {actual!r}, expected {expected!r})")
    if actual != expected:
        failures.append(name)


def make_page(lines):
    words = []
    for line_index, line in enumerate(lines):
        left = 0
        for text in line.split():
            words.append(OcrWord(text=text, confidence=92.0, left=left, top=line_index * 30,
                                 width=len(text) * 10, height=20, line_key=(0, 0, line_index)))
            left += len(text) * 10 + 10
    return OcrPage(words=words, width=1000, height=2000, sharpness=500.0,
                   rotation_degrees=0.0, elapsed_seconds=0.1)


page = make_page(["Order 78231", "Product: Samsung Galaxy S23 Ultra", "Total 4500.00"])
check("the document has a product field", len(extract_fields(page).of_kind("product")) > 0, True)

different = compare_message_with_document("my laptop arrived damaged", page)
check("a different product asks for confirmation, not a conflict", different.status, "needs_confirmation")

same = compare_message_with_document("my Samsung Galaxy arrived damaged", page)
check("the same product is not a conflict", same.status != "conflict", True)

print()
if failures:
    print(f"{len(failures)} check(s) failed: {failures}")
    sys.exit(1)
print("All product comparison checks passed.")