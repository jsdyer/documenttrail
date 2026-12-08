import test from "node:test";
import assert from "node:assert/strict";
import { compare } from "../web/model.mjs";
test("recover each version including accents, punctuation, insertion and removal", () => {
  const a = "école 1.\nsame\nold",
    b = "École 2!\nsame\nnew\nmore";
  const g = compare(a, b);
  for (const [text, drop, key] of [
    [a, "+", "before"],
    [b, "-", "after"],
  ])
    assert.equal(
      g
        .filter((x) => x[key])
        .map((x) =>
          x.parts
            .filter(([o]) => o !== drop)
            .map((x) => x[1])
            .join(""),
        )
        .join("\n"),
      text,
    );
});
test("identical text", () => assert(compare("a", "a")[0].same));
