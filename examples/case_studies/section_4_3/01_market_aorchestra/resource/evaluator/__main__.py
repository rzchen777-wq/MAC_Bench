"""Score a saved application state with the bundled verifier."""
import argparse
import json
from pathlib import Path

from .evaluation import evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verifier', type=Path, required=True)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--max-steps', type=int, default=20_000_000)
    args = parser.parse_args()
    result = evaluate(json.loads(args.verifier.read_text()), json.loads(args.state.read_text()),
                      max_steps=args.max_steps)
    output = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        with args.output.open('x') as stream:
            stream.write(output)
    else:
        print(output, end='')


if __name__ == '__main__':
    main()
