"""Check that the bilingual language-tool evaluation keeps every number/date token."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.language_tools import NUMBER_DATE_RE

DATA = Path(__file__).resolve().parents[1] / 'tests' / 'evals' / 'language_tools_passages.json'


def main():
    cases = json.loads(DATA.read_text(encoding='utf-8'))
    assert len(cases) >= 30, 'Add at least 30 evaluation passages.'
    assert {'en', 'sw'} <= {case['language'] for case in cases}, 'Include English and Kiswahili passages.'
    assert {'tax', 'contract', 'school', 'receipt'} <= {case['domain'] for case in cases}
    failures = []
    for index, case in enumerate(cases, 1):
        source = {value.casefold() for value in NUMBER_DATE_RE.findall(case['source'])}
        translated = {value.casefold() for value in NUMBER_DATE_RE.findall(case['translation'])}
        missing = sorted(source - translated)
        if missing:
            failures.append(f"passage {index} ({case['language']}/{case['domain']}): missing {', '.join(missing)}")
    if failures:
        raise SystemExit('\n'.join(failures))
    print(f"Language evaluation passed: {len(cases)} passages preserve detected numbers and dates.")


if __name__ == '__main__':
    main()
