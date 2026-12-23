"""Indian states and union territories, and the names used to spot them in a story."""

from __future__ import annotations

import re

STATES: dict[str, tuple[str, ...]] = {
    "Andhra Pradesh": ("Andhra Pradesh", "Amaravati", "Vijayawada", "Visakhapatnam"),
    "Arunachal Pradesh": ("Arunachal Pradesh", "Arunachal", "Itanagar"),
    "Assam": ("Assam", "Guwahati", "Dispur"),
    "Bihar": ("Bihar", "Patna"),
    "Chhattisgarh": ("Chhattisgarh", "Raipur"),
    "Goa": ("Goa", "Panaji"),
    "Gujarat": ("Gujarat", "Gandhinagar", "Ahmedabad"),
    "Haryana": ("Haryana", "Gurugram"),
    "Himachal Pradesh": ("Himachal Pradesh", "Himachal", "Shimla"),
    "Jharkhand": ("Jharkhand", "Ranchi"),
    "Karnataka": ("Karnataka", "Bengaluru", "Bangalore"),
    "Kerala": ("Kerala", "Keralam", "Thiruvananthapuram", "Kochi"),
    "Madhya Pradesh": ("Madhya Pradesh", "Bhopal", "Indore"),
    "Maharashtra": ("Maharashtra", "Mumbai", "Pune", "Nagpur"),
    "Manipur": ("Manipur", "Imphal"),
    "Meghalaya": ("Meghalaya", "Shillong"),
    "Mizoram": ("Mizoram", "Aizawl"),
    "Nagaland": ("Nagaland", "Kohima", "Dimapur"),
    "Odisha": ("Odisha", "Bhubaneswar"),
    "Punjab": ("Punjab", "Amritsar", "Ludhiana"),
    "Rajasthan": ("Rajasthan", "Jaipur"),
    "Sikkim": ("Sikkim", "Gangtok"),
    "Tamil Nadu": ("Tamil Nadu", "Chennai"),
    "Telangana": ("Telangana", "Hyderabad"),
    "Tripura": ("Tripura", "Agartala"),
    "Uttar Pradesh": ("Uttar Pradesh", "Lucknow", "Noida"),
    "Uttarakhand": ("Uttarakhand", "Dehradun"),
    "West Bengal": ("West Bengal", "Kolkata"),
}

UNION_TERRITORIES: dict[str, tuple[str, ...]] = {
    "Andaman and Nicobar Islands": ("Andaman", "Nicobar", "Port Blair", "Sri Vijaya Puram"),
    "Chandigarh": ("Chandigarh",),
    "Dadra and Nagar Haveli and Daman and Diu": ("Dadra and Nagar Haveli", "Daman and Diu", "Silvassa"),
    "Delhi": ("Delhi government", "Delhi Assembly", "Delhi Chief Minister", "Delhi CM", "Delhi Cabinet"),
    "Jammu and Kashmir": ("Jammu and Kashmir", "Jammu & Kashmir", "J&K", "Srinagar", "Kashmir"),
    "Ladakh": ("Ladakh", "Leh", "Kargil"),
    "Lakshadweep": ("Lakshadweep", "Kavaratti"),
    "Puducherry": ("Puducherry", "Pondicherry"),
}

ALL_REGIONS = {**STATES, **UNION_TERRITORIES}

_PATTERNS = {
    name: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(a) for a in aliases) + r")(?!\w)")
    for name, aliases in ALL_REGIONS.items()
}


def regions_in(text: str) -> list[str]:
    """States and union territories named in the text, in alphabetical order."""
    return sorted(name for name, pattern in _PATTERNS.items() if pattern.search(text))


def match_region(name: str) -> str | None:
    """Turn a loosely written name into the standard one."""
    wanted = name.strip().lower()
    for region, aliases in ALL_REGIONS.items():
        if wanted == region.lower() or wanted in (a.lower() for a in aliases):
            return region
    return "Delhi" if wanted in {"delhi", "new delhi"} else None


def search_groups(size: int = 6) -> list[list[str]]:
    """Regions in groups, so that all 36 can be searched with a few requests."""
    names = [aliases[0] if region != "Delhi" else "Delhi government" for region, aliases in ALL_REGIONS.items()]
    return [names[i : i + size] for i in range(0, len(names), size)]
