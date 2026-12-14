import sys

from src.multilingual import config, dialogue, summary

failures = []


def check(name, actual, expected):
    status = "PASS" if actual == expected else "FAIL"
    print(f"{status}: {name} (got {actual!r}, expected {expected!r})")
    if actual != expected:
        failures.append(name)


cfg = config.get_config()


def intents_of(message):
    _, result = dialogue.handle_message(summary.empty_state("en"), message, cfg, "")
    return set(result.get("intents") or [])


check("reviewer sentence has no invented delivery request",
      intents_of("mera refund kab milega ORD-9999 aur cancel bhi karna hai"), {"refund", "cancel_order"})
check("'bhi karna' alone is only a cancellation", intents_of("cancel bhi karna hai"), {"cancel_order"})
check("English delivery problem is still found", "delivery_issue" in intents_of("my parcel arrived damaged"), True)
check("Hindi delivery problem is still found", "delivery_issue" in intents_of("mera parcel kharab aaya hai"), True)

print()
if failures:
    print(f"{len(failures)} check(s) failed: {failures}")
    sys.exit(1)
print("All intent review checks passed.")