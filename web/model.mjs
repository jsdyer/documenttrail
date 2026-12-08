// Longest common subsequence after trimming equal ends. Fall back to an exact
// block replacement when a very large rewrite would require a quadratic table.
function align(left, right) {
  let i = 0,
    a = left.length,
    b = right.length;
  const out = [];
  while (i < a && i < b && left[i] === right[i]) out.push(["=", left[i++]]);
  while (a > i && b > i && left[a - 1] === right[b - 1]) {
    a--;
    b--;
  }
  let x = i,
    y = i;
  if ((a - i) * (b - i) <= 1500000 && a > i && b > i) {
    const w = b - i + 1,
      m = new Uint32Array((a - i + 1) * w);
    for (let j = a - 1; j >= i; j--)
      for (let k = b - 1; k >= i; k--) {
        const t = (j - i) * w + k - i;
        m[t] =
          left[j] === right[k]
            ? 1 + m[t + w + 1]
            : Math.max(m[t + w], m[t + 1]);
      }
    while (x < a && y < b) {
      const t = (x - i) * w + y - i;
      if (left[x] === right[y]) {
        out.push(["=", left[x++]]);
        y++;
      } else if (m[t + w] >= m[t + 1]) out.push(["-", left[x++]]);
      else out.push(["+", right[y++]]);
    }
  }
  while (x < a) out.push(["-", left[x++]]);
  while (y < b) out.push(["+", right[y++]]);
  while (x < left.length) out.push(["=", left[x++]]);
  return out;
}
const tokens = (s) =>
  s.match(/[\p{L}\p{M}\p{N}]+|\s+|[^\s\p{L}\p{M}\p{N}]/gu) || [];
export function compare(a, b) {
  const groups = [];
  for (const [op, line] of align(a.split("\n"), b.split("\n"))) {
    if (groups.at(-1)?.same !== (op === "="))
      groups.push({ same: op === "=", a: [], b: [] });
    if (op !== "+") groups.at(-1).a.push(line);
    if (op !== "-") groups.at(-1).b.push(line);
  }
  return groups.map((g) => ({
    same: g.same,
    before: g.a.length,
    after: g.b.length,
    parts: g.same
      ? [["=", g.a.join("\n")]]
      : align(tokens(g.a.join("\n")), tokens(g.b.join("\n"))),
  }));
}
