import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { hindi } from "../avyukt_backend/static/hindi.js";

const LABELS = ["person", "bicycle", "car", "motorcycle", "bus", "truck", "cat", "dog", "horse", "sheep", "cow"];

test("every notice for the filming rider has Hindi words", () => {
  for (const label of LABELS) assert.match(hindi(`Caution: ${label} close ahead`), /^सावधान! [^a-z]+$/i);
  assert.equal(hindi("Caution: car and person close ahead"), "सावधान! आगे पास में कार और व्यक्ति");
});

test("every warning that the server can send has Hindi words", () => {
  const app = readFileSync(new URL("../avyukt_backend/app.py", import.meta.url), "utf8");
  const code = app.slice(app.indexOf("def _rider_message"));
  const texts = [...code.slice(0, code.indexOf("\n\n\n")).matchAll(/"(Caution[^"]+|[A-Z][^"]+\.)"/g)].map((m) => m[1]);
  assert.ok(texts.length >= 2, "found in app.py");
  for (const text of texts) assert.ok(hindi(text), text);
});

test("an unknown text is not guessed", () => {
  assert.equal(hindi("Something else"), null);
  assert.equal(hindi("Caution: elephant close ahead"), null);
});
