// The spoken warnings in Hindi. Only known texts are translated, nothing is guessed.

const THINGS = {
  person: "व्यक्ति", bicycle: "साइकिल", car: "कार", motorcycle: "मोटरसाइकिल", bus: "बस", truck: "ट्रक",
  cat: "बिल्ली", dog: "कुत्ता", horse: "घोड़ा", sheep: "भेड़", cow: "गाय",
};
const TEXTS = {
  "Caution. Possible stationary obstruction ahead.": "सावधान! आगे सड़क पर रुकावट हो सकती है।",
  "Caution. Visibility is severely reduced ahead.": "सावधान! आगे बहुत कम दिखाई दे रहा है।",
  "Caution. Visibility is reduced ahead.": "सावधान! आगे कम दिखाई दे रहा है।",
};

/** The Hindi words for a warning, or null if there are none. */
export function hindi(text) {
  if (TEXTS[text]) return TEXTS[text];
  const things = /^Caution: (.+) close ahead$/.exec(text)?.[1].split(" and ").map((name) => THINGS[name]);
  return things?.every(Boolean) ? `सावधान! आगे पास में ${things.join(" और ")}` : null;
}
