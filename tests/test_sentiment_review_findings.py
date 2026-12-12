import sys

from src.sentiment.classify import classify_message

failures = []


def check(name, actual, expected):
    status = "PASS" if actual == expected else "FAIL"
    print(f"{status}: {name} (got {actual!r}, expected {expected!r})")
    if actual != expected:
        failures.append(name)


for text in (
    "Wow, amazing service, my parcel took a month to arrive",
    "Thanks a lot for ignoring me for three days",
    "This is just wonderful, my phone exploded",
):
    check(f"sarcasm: {text[:32]}", classify_message(text).get("label"), "sarcastic")

for name, text in {
    "tamil_romanised": "Enakku romba kovam, order innum varala",
    "telugu_romanised": "Naaku chala kopam ga undi, order inka raaledu",
    "kannada_romanised": "Nanage tumba kopa bandide, order innu baralilla",
}.items():
    label = classify_message(text).get("label")
    check(f"{name} is angry, not neutral", label in ("negative", "frustrated", "urgent"), True)

check("address text is neutral", classify_message("court road address").get("label"), "neutral")
check(
    "plain praise stays positive",
    classify_message("Thank you, the delivery was quick and the product is great").get("label"),
    "positive",
)

print()
if failures:
    print(f"{len(failures)} check(s) failed: {failures}")
    sys.exit(1)
print("All sentiment review checks passed.")
