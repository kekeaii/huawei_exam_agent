import sys

lines = [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]
if not lines:
    sys.exit(0)

t = int(lines[0])
for i in range(1, t + 1):
    name = lines[i].lower()
    counts = {}
    for ch in name:
        if "a" <= ch <= "z":
            counts[ch] = counts.get(ch, 0) + 1
    score = 0
    beauty = 26
    for freq in sorted(counts.values(), reverse=True):
        score += freq * beauty
        beauty -= 1
    print(score)
