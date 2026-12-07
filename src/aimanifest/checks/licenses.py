"""License warnings, from what the online lookup found. This is not legal advice."""
import re
from urllib.parse import quote

from ..core.model import Component, Finding

# e.g. cc-by-nc-4.0, cc-by-nc-sa-4.0, some-noncommercial-license
NONCOMMERCIAL = re.compile(r"(?<![a-z])nc(?![a-z])|non[- _]?commercial", re.IGNORECASE)


def _terms(component: Component) -> str:
    info = component.info
    return info.get("licenseLink") or "https://huggingface.co/" + quote(info.get("id") or component.id)


def check(components: list[Component]) -> list[Finding]:
    findings = []
    for component in components:
        info = component.info
        if not info or info["status"] != "found":
            continue  # nothing is known, so nothing is claimed
        license_name = info.get("license")
        if license_name and NONCOMMERCIAL.search(license_name):
            rule, note = "noncommercial-license", license_name
        elif info.get("custom"):
            rule, note = "custom-license", f"{license_name or 'unnamed'}, terms: {_terms(component)}"
        elif not license_name:
            rule, note = "no-license", None
        else:
            continue
        findings += [Finding(rule, "medium", e, component.id, note=note) for e in component.evidence]
    return findings
