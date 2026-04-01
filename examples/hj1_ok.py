import sys

text = sys.stdin.read().strip()
parts = text.split()
print(len(parts[-1]) if parts else 0)
