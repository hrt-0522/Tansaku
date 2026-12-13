import html from "../index.html?raw";
import svg from "../public/favicon.svg?raw";

test("index.html はファビコン（SVG）を指す", () => {
  expect(html).toMatch(/<link rel="icon" type="image\/svg\+xml" href="\/favicon.svg" \/>/);
});

test("ファビコンは public に置いた SVG", () => {
  expect(svg).toMatch(/^<svg [^>]*viewBox="0 0 32 32"/);
  expect(svg).toContain("</svg>");
});
