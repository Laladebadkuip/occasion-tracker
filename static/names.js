// Short, consistent car names in place of the sellers' headlines. Plain browser script; node can require it.
// The scan, search, grouping and series detection keep using the original text.
(function (root) {
  const ENTITIES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };
  const decode = (text) => text.replace(/&(?:#(\d{1,6})|#x([\da-f]{1,5})|([a-z]+));/gi, (all, dec, hex, name) => {
    const code = dec ? +dec : hex ? parseInt(hex, 16) : 0;
    return code ? (code <= 0x10ffff ? String.fromCodePoint(code) : " ") : ENTITIES[name?.toLowerCase()] ?? all;
  });

  /** The seller's own words: title and version without markup. */
  function adText(ad) {
    // Older sources repeat the sale type in the version. The tag already says it.
    const version = ad.auction ? String(ad.version || "").replace(/^Auction\b(?: \([^)]*\)|, ends \d+ \w+)?[\s·,]*/, "") : ad.version;
    return decode([ad.title, version].filter(Boolean).join(" ")).replace(/<[^>]*(?:>|$)/g, " ").replace(/\s+/g, " ").trim();
  }

  // One spelling for "Cup250", "360CUP", "111 S", "V6S" and "350ch".
  const plain = (text) => ` ${text.toLowerCase()} `.replace(/\belisesport\b/g, "elise sport")
    .replace(/\bv6s\b/g, "v6 s").replace(/\b(111|135)[ -]?([rs])\b/g, "$1$2")
    .replace(/\b(sport|cup|race|sprint|s)[ -]?(\d{3})(?=\D)/g, "$1 $2").replace(/\b(\d{3})[ -]?(sport|cup)\b/g, "$1 $2")
    .replace(/(\d{3})(?=(?:bhp|hp|ps|pk|ch|cv|hk|kw)\b)/g, "$1 ")
    // Tyres and parts named after the Cup say nothing about the version.
    .replace(/\b(?:pilot sport|seats|wheels|sedili|si[eè]ges?|jantes?|felgen) cup(?: ?2)?\b|\bcup[ -]?(?:2\b|(?:pack|kit|seat|sitz|tyre|wing|spoiler|splitter)\w*)/g, ",");

  const S = /(?<!['’´])\bs\b(?!['’])/, R = /(?<!['’´])\br\b/;
  const CHARGED = /\bsupercharg|\bkompressor|\bcompresseur|\bvolumetric/;
  const between = (n, low, high) => n >= low && n <= high;

  // Versions that say everything. Set by hand, they win over the ad's text and power.
  const PLAIN_GROUPS = { "s1-std": "", "s1-111s": "111S", "s2-rover": "", "s2-rover-111s": "111S", "s2-toy-s": "S", "s2-toy-sc": "SC" };

  function eliseVersion(t, ad, own) {
    const has = (pattern) => pattern.test(t), hp = ad.bhp || 0, year = ad.year || 0, group = ad.group || "";
    if (ad.group_manual && Object.hasOwn(PLAIN_GROUPS, group)) return PLAIN_GROUPS[group];
    if (ad.group_manual && group === "s2-toy-r") return has(R) || year >= 2007 ? "R" : "111R";
    const special = has(/\bsport 160\b|\b160 sport\b/) ? "Sport 160" : has(/\bsport 190\b/) ? "Sport 190"
      : has(/\b135r\b/) ? "135R" : has(/\bsport 135\b/) ? "Sport 135" : "";
    // The group and the hint can rest on a word elsewhere on the ad's page. The standard 120 hp rules a 111S out.
    const vvc = /\b111s\b/.test(own) || (/^s[12]-.*111s$/.test(group) && !between(hp, 110, 125));
    if (ad.series === "S1" || !ad.series) {
      if (special) return special;
      if (vvc) return "111S";
      if (!ad.series) return has(/\b111r\b/) ? "111R" : has(/\bsc\b/) ? "SC" : has(S) ? "S" : "";
      if (has(/\bs1 135\b/)) return "Sport 135";
      if (group !== "s1-sport") return "";
      // The Sport 160 arrived in 2000. An earlier car with that power is tuned.
      return between(hp, 150, 163) && year >= 2000 ? "Sport 160" : between(hp, 130, 139) ? "Sport 135" : "";
    }
    if (ad.series === "S2") {
      if (special) return special;
      if (group === "s2-rover-111s") return vvc ? "111S" : "";
      if (group === "s2-toy-sc" || has(/\bsc\b/)) {
        if (has(/\b111r\b/)) return "111R Supercharged";
        // The SC arrived in 2008.
        return has(/\bsc\b/) || (between(hp, 213, 222) && (!year || year >= 2008)) ? "SC" : has(CHARGED) ? "Supercharged" : "";
      }
      if (has(/\b111r\b/)) return "111R";
      // The 111R of 2004 became the R for model year 2007. Dutch sites call both R.
      const early = year && year < 2006, r = has(R) ? (early ? "111R" : "R") : "";
      if (group === "s2-toy-r") return r || (year >= 2007 ? "R" : year >= 2004 || !year ? "111R" : "");
      if (group === "s2-toy-s") return has(S) || between(hp, 130, 137) ? "S" : "";
      return group !== "s2-other" ? "" : vvc ? "111S" : r || (has(CHARGED) ? "Supercharged" : "");
    }
    if (ad.series === "S3") {
      const racer = has(/\bclub racer\b|\bcr\b/) ? " Club Racer" : "";
      if (group === "s3-final") {
        const cup = has(/\bcup 250\b|\b250 cup\b/), sport = has(/\b24[03]\b/);
        return (cup ? "Cup 250 " : sport || between(hp, 236, 241) ? "Sport 240 " : "") + "Final Edition";
      }
      if (has(/\bpb-?r\b/)) return "Cup PB-R";
      const cup = t.match(/\bcup (2[2-6]0)\b|\b(2[2-6]0) cup\b/);
      if (cup) return `Cup ${cup[1] || cup[2]}`;
      if (group === "s3-cup") return racer ? racer.trim() : between(hp, 241, 248) && year >= 2016 ? "Cup 250"
        : has(/\b220\b/) && year >= 2016 ? "Sport 220" : has(S) ? "S" : "";
      if (has(/\bsprint\b/)) return has(/\b220\b/) || between(hp, 210, 225) ? "Sprint 220" : "Sprint";
      const small = group === "s3-16" || has(/\b1[.,]6/) || between(hp, 130, 137);
      if (small && group !== "s3-s") return racer ? "1.6 Club Racer" : has(/\bsport\b/) && year >= 2015 ? "Sport 1.6" : "1.6";
      if (racer) return `${has(S) ? "S" : ""}${racer}`.trim();
      if (has(/\bsport 220\b|\b220 sport\b/)) return "Sport 220";
      if (group === "s3-s" && has(/\bcup\b/)) return "Cup 220";
      const strong = group === "s3-s" || between(hp, 210, 225);
      // The S became the Sport 220 for model year 2016.
      if (strong) return year >= 2016 ? "Sport 220" : "S";
      return has(S) ? "S" : has(/\bsport\b/) ? "Sport" : "";
    }
    return "";
  }

  function exigeVersion(t, ad, own) {
    const has = (pattern) => pattern.test(t), hp = ad.bhp || 0, group = ad.group || "";
    if (ad.series === "S1") return group === "ex1-190" ? "190" : "";
    if (ad.series === "S2") {
      if (/^ex2-(?:ed|cup|other)$/.test(group) && has(/\b240 ?r\b/)) return "240R";
      const cup = t.match(/\bcup (190|240|255|260)\b|\b(190|240|255|260) cup\b/);
      if (cup && group === "ex2-cup") return `Cup ${cup[1] || cup[2]}`;
      if (group === "ex2-cup") return has(/\bcup rac/) ? "Cup Racer" : has(/\bcup\b/) ? "Cup" : has(/\bs 260\b/) ? "S 260" : "";
      if (group === "ex2-ed") return has(/\b(?:s 240|240 s)\b/) ? "S 240" : has(/\b(?:s 260|260 s)\b/) ? "S 260" : has(S) ? "S" : "";
      if (group === "ex2-240") {
        if (has(/\bs 240\b(?! ?(?:bhp|hp|ps|pk|ch|cv|hk))/)) return "S 240";
        return has(/\bperformance\b|\bpp\b/) ? "S Performance Pack" : "S 240";
      }
      if (group === "ex2-s") return "S";
      if (group !== "ex2-other") return "";
      const number = t.match(/\bs (2[246]0)\b/)?.[1];
      return number > 220 ? `S ${number}` : number || has(S) ? "S" : has(CHARGED) ? "Supercharged" : "";
    }
    if (ad.series === "S3") {
      if (group === "ex3-cup" || (!ad.group_manual && has(/\bcup\b/))) {
        const cup = t.match(/\bcup (3[68]0|430)\b|\b(3[68]0|430) cup\b/), number = cup && (cup[1] || cup[2]);
        const known = number || (between(hp, 353, 357) ? "360" : between(hp, 422, 431) ? "430" : "");
        const name = known === "360" ? "360 Cup" : known ? `Cup ${known}` : has(/\brace 380\b/) ? "Race 380" : has(/\bcup r\b/) ? "Cup R" : "V6 Cup";
        return name + (has(/\bfinal edition\b|\bfe\b/) ? " Final Edition" : "");
      }
      if (group === "ex3-final") {
        const number = has(/\b390\b/) || between(hp, 390, 400) ? "390" : has(/\b420\b/) || between(hp, 412, 422) ? "420" : "";
        return `${number && `Sport ${number} `}Final Edition`;
      }
      const sport = { "ex3-350": "Sport 350", "ex3-380": "Sport 380", "ex3-410": "Sport 410" }[group];
      const racer = has(/\bclub racer\b/) ? " Club Racer" : "";
      if (sport) return sport + racer;
      // Leparking files other cars under its LF1 label, so there only the seller's words count.
      if (/\blf1\b/.test(ad.source === "leparking" ? plain(String(ad.version || "")) : own)) return "LF1";
      if (has(/\bvictory\b/)) return "Victory Edition";
      if (group === "ex3-s") return "V6 S" + racer;
      const named = t.match(/\bsport (3[58]0|390|4[12]0)\b|\b(3[58]0|390|4[12]0) sport\b/);
      return named ? `Sport ${named[1] || named[2]}` : has(S) ? "V6 S" : has(/\bsport\b/) ? "Sport" : "";
    }
    return "";
  }

  // Limited runs and factory trims, on top of the version.
  function editions(t, ad, elise) {
    const has = (pattern) => pattern.test(t), names = [];
    const type = t.match(/\btype[ -]?(23|25|49|72)\b/);
    if (type) names.push(`Type ${type[1]}`);
    // Type 72 already is the John Player Special livery.
    else if (has(/\bjohn player special\b|(?<!livr[ée]e )\bjps\b(?! ?(?:dekor|look|livery|style))/)) names.push("JPS");
    if (has(/\bmill?enn?ium\b/)) names.push("Millennium Edition");
    if (ad.series === "S1" && has(/\b50th\b/)) names.push("50th Anniversary");
    if (ad.series === "S3") {
      if (has(/\b20th (?:anni|edition)/)) names.push("20th Anniversary");
      if (has(/\b70(?:th)? ?anni/)) names.push("70th Anniversary");
      if (elise && has(/\bheritage\b/)) names.push("Heritage Edition");
      if (elise && has(/\bgp edition\b/)) names.push("GP Edition");
    }
    if (elise && has(/\brace ?tech\b/)) names.push("Race Tech");
    if (elise && has(/\bcalifornia (?:edition|special)\b/)) names.push("California Edition");
    if (!elise && ad.series === "S2") {
      for (const [pattern, name] of [[/\bbritish gt\b/, "British GT"], [/\bscura\b/, "Scura"], [/\bstealth\b/, "Stealth"],
        [/\brgb\b/, "RGB Edition"], [/\bmatte black\b/, "Matte Black"], [/\bclub racer\b/, "Club Racer"], [/\bsprint\b/, "Sprint"]]) {
        if (has(pattern)) names.push(name);
      }
    }
    // Every Elise is open, and the first two Exiges were coupés.
    if (!elise && ad.series === "S3" && has(/\broadster\b|\bcabrio|\bconvertible\b|\bsoft ?top\b/)) names.push("Roadster");
    return names;
  }

  // What a buyer must know before opening the ad: another engine, a power kit, damage.
  function remarks(t, version) {
    const notes = [];
    // A long name is cut off at the end of its card, so the warnings come first.
    if (/(?<!\b(?:not|never|un|no) ?)\bdamaged\b|\bunfall(?:wagen|auto|schaden)\b|\bbeschädigt|\baccident[ée]e?\b(?![ -]free)|\bincidentat[ao]\b|\bschadeauto\b|\bcat(?:egory)? ?[nscd]\b/.test(t)) notes.push("damaged");
    if (/\b(?:track|circuit|race) (?:use )?only\b|\bcircuit uniquement\b|\bnur (?:für die )?rennstrecke\b/.test(t)) notes.push("track only");
    if (/\breplika\b|\breplica\b/.test(t)) notes.push("replica");
    const honda = t.match(/\b(k2[04]|b18)\w*/);
    if (honda) notes.push(`Honda ${honda[1].toUpperCase()}`);
    else if (/\bhonda\b/.test(t)) notes.push("Honda engine");
    else if (/\bduratec\b/.test(t)) notes.push("Ford Duratec");
    else if (/\bzetec\b/.test(t)) notes.push("Ford Zetec");
    else if (/\bcosworth\b/.test(t)) notes.push("Cosworth engine");
    const kit = t.match(/\b(?:ex|kt) ?([2-6]\d\d)h?\b/);
    if (kit) notes.push(`Komo-Tec ${kit[1]}`);
    else if (/\bkomo[ -]?tec/.test(t)) {
      // "Komo-Tec carbon" is a part, and a number that belongs to the version is no kit.
      const number = [/\bkomo[ -]?tec(?:[ -]kit)?[ -]?([2-6]\d\d)h?\b/, /\b([2-6]\d\d) (?:bhp|hp|ps|pk|ch|cv)\b/]
        .map((pattern) => t.match(pattern)?.[1]).find((n) => n >= 250 && !version.includes(n));
      if (number) notes.push(`Komo-Tec ${number}`);
      else if (/\bkit komo|\bkomo[ -]?tec[ -](?:kit|upgrade)|\b(?:pr[eé]paration|optimisations?) komo/.test(t)) notes.push("Komo-Tec");
    }
    const jubu = t.match(/\bjubu ?([2-6]\d\d)?/);
    if (jubu) notes.push(jubu[1] ? `Jubu ${jubu[1]}` : "Jubu");
    return notes;
  }

  // Any other model: the seller's words without the year, the repeated name and the registry phrases.
  function tidy(text, make, model) {
    let rest = text.replace(/^\(?(?:19|20)\d\d\)?\s+/, "").replace(/\s*[|*•].*$/, "");
    for (const name of [`${make} ${model}`, make, model]) {
      const start = rest.toLowerCase().indexOf(name.toLowerCase());
      if (start === 0) rest = rest.slice(name.length).trim();
    }
    rest = rest.replace(/^[\s,:–-]+/, "");
    const again = rest.toLowerCase().indexOf(`${make} ${model}`.toLowerCase());
    if (again > 0) rest = rest.slice(0, again).trim();
    return `${make} ${model} ${rest}`.trim();
  }

  /** The name to show. excluded: words that mark parts and other models, which keep the seller's words. */
  function carName(ad, make, model, excluded = []) {
    const text = adText(ad), key = `${make} ${model}`.toLowerCase();
    const elise = key === "lotus elise";
    if (!make || !model || excluded.some((word) => ` ${text} `.toLowerCase().includes(word.toLowerCase()))) return text || "Listing";
    if (!elise && key !== "lotus exige") return tidy(text, make, model);
    // The hint holds version names found on the ad's own page. It never carries a remark about the car.
    const own = plain(text), t = own + plain(String(ad.series_hint || ""));
    const version = elise ? eliseVersion(t, ad, own) : exigeVersion(t, ad, own);
    const extra = editions(t, ad, elise).filter((name) => !version.includes(name));
    const notes = remarks(own, version);
    return [make, model, ad.series, version, ...extra].filter(Boolean).join(" ") + (notes.length ? ` (${notes.join(", ")})` : "");
  }

  const api = { adText, carName };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else Object.assign(root, api);
})(this);
