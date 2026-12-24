const test = require("node:test");
const assert = require("node:assert");
const { adText, carName } = require("../static/names.js");
const presets = require("../static/presets.json");

const name = (model, series, group, headline, more) => carName({ title: `Lotus ${model}`, version: headline, series, group, ...more },
  "Lotus", model, presets[`Lotus|${model}`].exclude_match);
const elise = (...args) => name("Elise", ...args), exige = (...args) => name("Exige", ...args);

test("one name for every spelling of a version", () => {
  for (const headline of ["Cup250 - Carbon Sitze - Service neu", "1.8 Cup 250 Convertible 2dr Petrol Manual Euro 6 (246 ps)", "mk3 1.8 250 CUP"]) {
    assert.equal(elise("S3", "s3-cup", headline, { year: 2018 }), "Lotus Elise S3 Cup 250");
  }
  for (const headline of ["111 R - Airco | Dealer onderhouden |", "elise 111r 1.8i 192ch", "111-R"]) {
    assert.equal(elise("S2", "s2-toy-r", headline, { year: 2005 }), "Lotus Elise S2 111R");
  }
  assert.equal(exige("S3", "ex3-380", "380 Sport - Carbone extérieur complet"), "Lotus Exige S3 Sport 380");
  assert.equal(exige("S3", "ex3-cup", "V6 360CUP 46/50 numérotée"), "Lotus Exige S3 360 Cup");
  assert.equal(exige("S2", "ex2-cup", "cup260"), "Lotus Exige S2 Cup 260");
});

test("a base car has no version, and sales talk is dropped", () => {
  assert.equal(elise("S1", "s1-std", "1.8-16V 120 hardtop+softtop 43000 miles!"), "Lotus Elise S1");
  assert.equal(elise("S2", "s2-rover", "S2 1.8L 120 - LHD"), "Lotus Elise S2");
  assert.equal(exige("S2", "ex2-na", "Pequeño Manual de 5 Puertas"), "Lotus Exige S2");
  assert.equal(elise(null, null, ""), "Lotus Elise");
});

test("power names a version only when the ad does not, and only if it fits", () => {
  assert.equal(elise("S2", "s2-toy-r", "192 PS", { year: 2005, bhp: 189 }), "Lotus Elise S2 111R");
  assert.equal(elise("S2", "s2-toy-r", "192 PS", { year: 2008, bhp: 189 }), "Lotus Elise S2 R");
  assert.equal(elise("S2", "s2-toy-r", "", { year: 2001, bhp: 187 }), "Lotus Elise S2");
  assert.equal(elise("S3", "s3-s", "220 PS", { year: 2013, bhp: 217 }), "Lotus Elise S3 S");
  assert.equal(elise("S3", "s3-s", "220 PS", { year: 2018, bhp: 217 }), "Lotus Elise S3 Sport 220");
  assert.equal(elise("S3", "s3-cup", "286 PS", { year: 2018, bhp: 282 }), "Lotus Elise S3");
  assert.equal(elise("S1", "s1-sport", "155 PS", { year: 1998, bhp: 153 }), "Lotus Elise S1");
  assert.equal(elise("S1", "s1-111s", "1.8 120 ch MMC", { year: 1998, bhp: 118, series_hint: "111s" }), "Lotus Elise S1");
  assert.equal(elise("S2", "s2-toy-s", "", { year: 2008 }), "Lotus Elise S2");
});

test("the name follows the series and version of the listing", () => {
  assert.equal(exige("S3", "ex3-410", "Sport 350"), "Lotus Exige S3 Sport 410");
  assert.equal(elise("S2", "s2-rover-111s", ""), "Lotus Elise S2 111S");
  // Set by hand, the version wins over the text, the year and the power.
  const manual = { group_manual: true, year: 1998, bhp: 118 };
  assert.equal(elise("S1", "s1-111s", "1.8 120 ch", manual), "Lotus Elise S1 111S");
  assert.equal(elise("S2", "s2-rover", "111R", manual), "Lotus Elise S2");
  assert.equal(elise("S2", "s2-toy-r", "", manual), "Lotus Elise S2 111R");
});

test("editions and an open body stay", () => {
  assert.equal(elise("S1", "s1-ed", "RARISSIMA MILLENNIUM EDITION 50 PRODOTTE"), "Lotus Elise S1 Millennium Edition");
  assert.equal(elise("S2", "s2-rover-ed", "S2 série limitée JPS Type 72"), "Lotus Elise S2 Type 72");
  assert.equal(elise("S2", "s2-rover", "S2 - Rover Standard - JPS Dekor"), "Lotus Elise S2");
  assert.equal(elise("S3", "s3-final", "Cup 250 Final Edition | Sammlerfahrzeug 365km"), "Lotus Elise S3 Cup 250 Final Edition");
  assert.equal(elise("S3", "s3-final", "243 Sport 240 - Clim - Radio"), "Lotus Elise S3 Sport 240 Final Edition");
  assert.equal(exige("S3", "ex3-350", "Sport 350 70th Anniversaire"), "Lotus Exige S3 Sport 350 70th Anniversary");
  assert.equal(exige("S3", "ex3-s", "3.5 V6 S ROADSTER (350 CH) SPORT°HARD TOP"), "Lotus Exige S3 V6 S Roadster");
  assert.equal(exige("S2", "ex2-ed", "1.8i 16V S 240 Type 72"), "Lotus Exige S2 S 240 Type 72");
  // Leparking also puts its LF1 label on other cars.
  const lf1 = { title: "Lotus Exige Lf1", source: "leparking" };
  assert.equal(exige("S3", "ex3-s", "v6 350 s", lf1), "Lotus Exige S3 V6 S");
  assert.equal(exige("S3", "ex3-s", "350 sport *lf1 edition* nr 24*", lf1), "Lotus Exige S3 LF1");
});

test("another engine, a power kit and damage stay visible", () => {
  assert.equal(elise("S2", "s2-other", "S2 Honda K20 250PK 9000 RPM"), "Lotus Elise S2 (Honda K20)");
  assert.equal(exige("S3", "ex3-other", "S with KT 430 upgrade, damaged car"), "Lotus Exige S3 V6 S (damaged, Komo-Tec 430)");
  for (const headline of ["S V6 430Ch PREPARATION KOMOTEC", "S - komotec430 - Fahrwerk", "S EX430", "S kit Komotec 430h"]) {
    assert.equal(exige("S3", "ex3-s", headline), "Lotus Exige S3 V6 S (Komo-Tec 430)");
  }
  // A part, a dealer's name and the car's own number are no kit. Neither is a clean history damage.
  assert.equal(exige("S3", "ex3-410", "Sport 410 3.5 V6 | Komo-Tec Carbon | 1 Owner"), "Lotus Exige S3 Sport 410");
  assert.equal(exige("S3", "ex3-cup", "Cup 430-Komo-Tec-Auto Blip"), "Lotus Exige S3 Cup 430");
  for (const headline of ["Klappenauspuff unfallfrei", "accident-free", "never damaged", "not damaged"]) {
    assert.equal(exige("S2", "ex2-cup", `Cup 260 ${headline}`), "Lotus Exige S2 Cup 260");
  }
  assert.equal(elise("S1", "s1-sport", "S1 Sport 160 Replika - RHD"), "Lotus Elise S1 Sport 160 (replica)");
});

test("parts and other models keep the seller's words", () => {
  assert.equal(elise("S2", "s2-rover", "seats and other parts"), "Lotus Elise seats and other parts");
  const ad = { title: "2015 Mazda MX-5 1.5 Skyactiv | full history", version: "" };
  assert.equal(carName(ad, "Mazda", "MX-5"), "Mazda MX-5 1.5 Skyactiv");
  assert.equal(carName({}, "Mazda", "MX-5"), "Mazda MX-5");
  assert.equal(carName({}, "Lotus", "Elise"), "Lotus Elise");
});

test("the original text is readable", () => {
  assert.equal(adText({ title: "Lotus Exige", version: "race &amp; premium,  47&#039;500 km &lt;meta id=meta-viewport name=view" }),
    "Lotus Exige race & premium, 47'500 km");
  assert.equal(adText({ title: "Lotus Elise", version: "Auction (current bid) · 111S", auction: 1 }), "Lotus Elise 111S");
  assert.equal(adText({}), "");
});
