/**
 * Universal geo intent — mirrors backend `is_geo_query` / `is_ambiguous_local_places_query`
 * (apps/api/app/modules/web_search/geo_intent.py). Detects *how* the user asks
 * (proximity, distance), never *what* venue type. The phone reads it before
 * sending, to decide whether to read GPS. docs/fixtures/geo_intent_cases.json
 * holds this file and the server to the same answers.
 */

import { isLocalWeatherQuery } from "@/lib/places/localWeatherQuery";
import { venuePlace } from "@/lib/places/venuePlace";
import { trimTrailing } from "@/lib/textRuns";

const NEARBY_INTENT =
  /\b(near\s+me|nearby|around\s+here|in(?:\s+this)?\s+town|close\s+(?:by|to\s+me)|(?:the\s+)?(?:nearest|closest))\b/i;

/** Abstract "nearest X" subjects (server `_NON_GEOGRAPHIC_NEAREST_WORDS`): not a maps search. */
const NON_GEOGRAPHIC_NEAREST_WORDS = (
  "number numbers integer prime multiple match deadline star planet galaxy sun moon approach " +
  "analogy synonym equivalent friend relative cousin neighbor neighbour guess approximation " +
  "solution competitor rival"
).split(" ");
const BEST_NEAR_WORDS = ["in", "near", "around", "by"];

/** How far past "nearest", "best" or "distance" the server's scans look (`_GEO_PHRASE_GAP`). */
const GEO_PHRASE_GAP = 120;
/** Python's `str.isalnum`, which bounds a word in those scans. */
const ALNUM = /[\p{L}\p{N}]/u;

/** Server `_find_word`: where `word` stands whole in lowercase code points `chars`, else -1. */
function findWord(chars: readonly string[], word: string, start = 0): number {
  let i = start;
  while (i + word.length <= chars.length) {
    let hit = true;
    for (let k = 0; k < word.length && hit; k += 1) hit = chars[i + k] === word[k];
    if (!hit) {
      i += 1;
      continue;
    }
    const after = i + word.length;
    const beforeOk = i === 0 || !ALNUM.test(chars[i - 1]!);
    const afterOk = after >= chars.length || !ALNUM.test(chars[after]!);
    if (beforeOk && afterOk) return i;
    i = after;
  }
  return -1;
}

/**
 * A whole `anchor` with one of `words` within the next 120 characters, across
 * lines, as the server scans: `non_geographic_nearest`, `best_near_phrase` and
 * (first anchor only) `distance_between_phrase`. Code points, as Python counts.
 */
function wordFollows(
  text: string,
  anchor: string,
  words: readonly string[],
  firstOnly = false,
): boolean {
  const chars = Array.from(text.toLowerCase());
  let start = 0;
  for (;;) {
    const i = findWord(chars, anchor, start);
    if (i === -1) return false;
    const rest = chars.slice(i + anchor.length, i + anchor.length + GEO_PHRASE_GAP);
    if (words.some((word) => findWord(rest, word) !== -1)) return true;
    if (firstOnly) return false;
    start = i + 1;
  }
}

/**
 * Server `rounds_to_nearest`: "to the nearest degree" rounds a value, never a place. Only
 * "to the nearest" (or "round … nearest") rounds, in a sentence that says so (round, correct,
 * accurate, answer) or a comma sets it apart, or one that goes nowhere ("directions to the
 * nearest pharmacy" goes somewhere); a bare "nearest X" and near me stay places.
 */
const TO_THE_NEAREST = /\bto\s+the\s+(?:nearest|closest)\b/gi;
const ROUND_NEAREST = /\bround(?:ed|ing|s)?\b[^.?!\n]{0,120}?\b(?:nearest|closest)\b/i;
const ROUNDING_CUE =
  /\b(?:round\w*|correct\w*|accurate\w*|answers?|express\w*|approximat\w*|estimat\w*|precis\w*)\b|,\s*$/i;
const GOING = new RegExp(
  [
    String.raw`\b(?:get|gets|getting|got|go|goes|going|went|walk\w*|driv\w*|drove|head\w*|ride|rides`,
    String.raw`|riding|rode|travel\w*|run|runs|running|ran|way|route|directions?|distance|far|trip`,
    String.raw`|commute|take|takes|taking|took|bus|train|taxi|cab|uber|close|near|next|nearby|move`,
    String.raw`|moving|bring|send|map|how\s+(?:many|long))\b`,
  ].join(""),
  "i",
);
const NEAR_THE_USER = /\bnear\s+(?:me|here|us)\b|\bnearby\b|\baround\s+here\b/i;
const SENTENCE_END = /[.?!\n](?!\d)/g;

function roundsToNearest(text: string): boolean {
  if (NEAR_THE_USER.test(text)) return false;
  if (ROUND_NEAREST.test(text)) return true;
  for (const match of text.matchAll(TO_THE_NEAREST)) {
    let start = 0;
    for (const end of text.slice(0, match.index).matchAll(SENTENCE_END)) {
      start = end.index + end[0].length;
    }
    const before = text.slice(start, match.index);
    if (ROUNDING_CUE.test(before) || !GOING.test(before)) return true;
  }
  return false;
}

function nonGeographicNearest(text: string): boolean {
  return (
    roundsToNearest(text) ||
    wordFollows(text, "nearest", NON_GEOGRAPHIC_NEAREST_WORDS) ||
    wordFollows(text, "closest", NON_GEOGRAPHIC_NEAREST_WORDS)
  );
}

const IMPLICIT_LOCAL =
  /\b(where\s+(?:should|can|do)\s+(?:I|we)\s+(?:eat|get|find|go|stay|park)|where\s+to\s+(?:eat|go|get|stay|park)|what(?:'s| is)\s+(?:good|open)\s+(?:around|near|nearby))\b/i;

// A walk or drive across, around or along something ("walk across the Brooklyn
// Bridge") takes that thing's length, wherever the user is. "Walk over to
// Sara's" is still a trip from the user.
const ALONG_A_PLACE = String.raw`(?!\s+(?:(?:across|around|over|through|along)\b(?!\s+to\b)|the\s+length\s+of\b))`;

// "How far did it go in that time?" asks how far something moved: the car of
// the problem before it, a ball, a friend. A trip from the user is "how far is".
const HOW_FAR_IT_MOVED = [
  String.raw`(?!\s+(?:does|did|do|will|would|can|could|has|had|have)\s+`,
  String.raw`(?:it|she|he|they|we|you|(?:the|this|that)\s+[a-z]+)\s+`,
  String.raw`(?:go|goes|gone|went|get|got|travel\w*|fall\w*|fell|move\w*|fly|flies|flew|flown`,
  String.raw`|roll\w*|slide|slid|drift\w*|run|ran|swim|swam|jump\w*|cover\w*)\b)`,
].join("");

/** Keep in sync with apps/api/app/modules/web_search/distance_patterns.py `_DISTANCE_INTENT`. */
const DISTANCE_INTENT = new RegExp(
  [
    String.raw`\b(how\s+far${HOW_FAR_IT_MOVED}`,
    String.raw`|(?:walking|driving|drive|travel|commute)\s+(?:distance|time)|distance\s+(?:to|from)`,
    String.raw`|how\s+long\s+(?:to\s+get`,
    String.raw`|does\s+it\s+take\s+to\s+(?:get|reach|arrive|(?:drive|walk)${ALONG_A_PLACE})`,
    String.raw`|is\s+the\s+(?:trip|(?:drive|walk)${ALONG_A_PLACE}))`,
    String.raw`|(?:miles|km|kilometers?|kilometres?|minutes?)\s+(?:away|from\s+(?:me|here))`,
    String.raw`|directions?\s+to)\b`,
  ].join(""),
  "i",
);

const CLOCK_TIME = String.raw`(?:\d{1,2}(?::[0-5]\d)?\s*[ap]\.?m\b\.?|\d{1,2}:[0-5]\d\b|noon\b|midnight\b)`;

/**
 * "A bus leaves at 7:15am and arrives at 9:40am. How long is the trip?" is a
 * sum over the two times it states. "Arrive by 7pm" is a deadline and stays a
 * trip from the user.
 * Keep in sync with apps/api/app/modules/web_search/distance_patterns.py `_TIMETABLE`.
 */
const TIMETABLE = new RegExp(
  [
    String.raw`\b(?:leaves?|left|leaving|departs?|departed|departing|sets?\s+off)\b`,
    String.raw`(?:\s+\S+){0,3}?\s+${CLOCK_TIME}`,
    String.raw`.{0,80}?`,
    String.raw`\b(?:arrives?|arrived|arriving|reaches|reached|lands?|landed|gets\s+in|got\s+in)\b`,
    String.raw`(?:\s+(?!by\b)\S+){0,3}?\s+${CLOCK_TIME}`,
  ].join(""),
  "i",
);

/**
 * "How many miles is a 5k?" and "how many minutes in an hour?" convert a stated
 * amount. "How many miles is it to Hawassa?" is still a trip from the user.
 * Keep in sync with apps/api/app/modules/web_search/distance_patterns.py `_UNIT_CONVERSION`.
 */
const UNIT_CONVERSION = new RegExp(
  [
    String.raw`\bhow\s+many\s+(?:miles|kilometers|kilometres|km|minutes|mins)\s+`,
    String.raw`(?:(?:is|are)(?:\s+there)?(?:\s+in)?|in|makes?|equals?)\s+`,
    String.raw`(?:(?:a|an|one)\s+)?`,
    String.raw`(?:\d[\d,.]*\s*(?:k|km|kilomet(?:er|re)s?|mi|miles?|m|meters?|metres?|ft|feet|yards?`,
    String.raw`|h|hrs?|hours?|days?|weeks?|laps?|steps?)`,
    String.raw`|(?:half[\s-]?)?marathons?|kilomet(?:er|re)s?|miles?|hours?|days?|weeks?|months?`,
    String.raw`|years?|laps?)\b`,
  ].join(""),
  "i",
);

/** Keep in sync with apps/api/app/modules/web_search/distance_patterns.py `_MOTION_HOMEWORK`. */
const MOTION_HOMEWORK = new RegExp(
  [
    String.raw`\b(?:accelerat(?:e|es|ed|ing|ion)|decelerat(?:e|es|ed|ing|ion)|from\s+rest|kinematics`,
    String.raw`|projectile|free\s*falls?|pivot|fulcrum|lever|torque`,
    String.raw`|constant\s+(?:rate|acceleration|speed|velocity)|metres?\s+per\s+second|meters?\s+per\s+second`,
    // "A train leaves at 9am and travels at 60 km/h. How far has it gone?"
    String.raw`|km\s+(?:per|an)\s+hour|miles\s+(?:per|an)\s+hour|travel(?:s|ed|led)?\s+at|average\s+speed`,
    // "A ball is kicked at 40° ... how far does it go?" is a launch, not a trip.
    String.raw`|thrown|kicked(?!\s+off)|(?:above|below)\s+the\s+(?:horizontal|ground)`,
    // "How far is the image from the lens?" is optics, not the user's location.
    String.raw`|lens(?:es)?|mirror|focal|echo(?:es)?|pendulum|wavelength|refract\w*)\b`,
    // A speed unit may sit right on its number: "90km/h", "5m/s".
    String.raw`|(?<![A-Za-z])(?:m\s*\/\s*s|km\s*\/\s*h|kph|mph)\b`,
    String.raw`|\d\s*(?:cm|mm)\b|\d\s*°`,
  ].join(""),
  "i",
);

const FROM_USER =
  /\b(?:from\s+(?:me|here|my\s+(?:location|place))|to\s+me|where\s+i\s+am)\b/i;

/**
 * "How many minutes to the airport?" asks about a trip; "how many minutes in a
 * good nap" or "how many miles is a 5k run?" asks about a duration or a length.
 * Minutes, miles and km are a trip only beside where it goes or starts, or "away".
 * Keep in sync with apps/api/app/modules/web_search/distance_patterns.py `_HOW_MANY_ASKED` / `_TRIP_PLACE`.
 */
const HOW_MANY_ASKED = /\bhow\s+many\s+(?:minutes|mins|miles|kilometers|kilometres|km)\b/i;
const TRIP_PLACE =
  /\b(?:away|get(?:ting)?\s+(?:there|here|home)|(?:to|from)\s+(?:here|there|home|work|school|campus|town|downtown)|(?:to|from)\s+(?:the|my|our|your)\s+(?!(?:end|start|beginning|hour|time|next|last|first)\b)[a-z]+)\b/i;
// The server reads to/from in any case (`(?i:to|from)`) and only the place's capital as written.
const TRIP_NAMED_PLACE = /\b(?:[Tt][Oo]|[Ff][Rr][Oo][Mm])\s+[A-Z](?![\s'\u2019])/;

function tripHowManyPhrase(text: string): boolean {
  if (!HOW_MANY_ASKED.test(text)) return false;
  return TRIP_PLACE.test(text) || TRIP_NAMED_PLACE.test(text);
}

// “distance from A to B” names its origin and does not need the device's
// location. This also keeps geometry questions such as “distance from center
// to chord” out of the GPS shortcut. Only an explicit user-relative origin
// (“from me/here/my location”) may use device geo.
/** A fixed A-to-B distance names its own origin: "how far is the moon from the earth".
 * Keep in sync with apps/api/app/modules/web_search/distance_patterns.py `_FIXED_DISTANCE_FROM`. */
const FIXED_DISTANCE_FROM =
  /\bdistance\s+from\b|\bhow\s+far\s+(?:away\s+)?is\s+[\w' -]{1,40}?\s+from\s+(?!(?:me|here|my|our)\b)/i;

const AMBIGUOUS_NEARBY_SUBJECT =
  /\b(house|houses|home|homes|property|properties|building|buildings|apartment|apartments|condo|condos|flat|flats|unit|units)\b/i;

const QUALIFIED_NEARBY =
  /\b(for\s+sale|to\s+(?:buy|rent|lease)|for\s+rent|rentals?|buying|leasing|open\s+(?:now|today)|24\s*hours?|near\s+\d|at\s+\d|from\s+\d|\d+\s+\w+\s+(?:st|street|ave|avenue|rd|road|blvd|dr|drive|way|ln|lane)\b)\b/i;

const PROXIMITY_PHRASES = [
  /\bnear\s+me\b/i,
  /\bnearby\b/i,
  /\baround\s+here\b/i,
  /\bin(?:\s+this)?\s+town\b/i,
  /\bclose\s+(?:by|to\s+me)\b/i,
  /\b(?:the\s+)?(?:nearest|closest)\b/i,
  /\bbest\b/i,
];

/**
 * Mirrors backend `is_location_question` (apps/api/app/services/time/time_context.py)
 * — needs a fresh device fix. Matched, like the server, on `collapseWs` text with
 * curly apostrophes straightened.
 */
const LOCATION_QUESTION =
  /^(?:where am i(?: (?:at|right now|right nwo|now|currently))?\??|what(?:'s| is) my (?:current |currnet )?location(?: (?:right now|now))?\??|where(?:'s| is) my (?:current |currnet )?location(?: (?:right now|now))?\??|where(?:'re| are) we(?: (?:right now|now|currently))?\??|my (?:current |currnet )?location\??|location\??)[.!?]*$/i;

/** Zero-width marks iOS can leave in a message; the server's `collapse_ws` drops them. */
const FORMAT_CHARS = /[\u200b\u200c\u200d\ufeff\u2060]/g;

/** The server's `collapse_ws`: format marks dropped, every whitespace run one space. */
function collapseWs(text: string): string {
  return text.replace(FORMAT_CHARS, "").trim().split(/\s+/).join(" ");
}

/** The server's `straighten_apostrophes`: iOS smart punctuation types \u2019 and \u2018. */
function straightenApostrophes(text: string): string {
  return text.replace(/[\u2018\u2019]/g, "'");
}

const LOCATION_ASK_MAX_LEN = 80;
/** Written folded (letters only, no doubled letter: "current" is "curent"), or it never matches. */
const LOCATION_ASK_FOLDED = new Set([
  "whereami",
  "whereamiat",
  "whereamirightnow",
  "whereamirightnwo",
  "whereaminow",
  "whereamicurently",
  "whatsmylocation",
  "whatismylocation",
  "whatsmycurentlocation",
  "whatismycurentlocation",
  "wherismylocation",
  "wheresmylocation",
  "whereismylocation",
  "wherearewe",
  "wherearewenow",
  "wherearewerightnow",
  "wherearewecurently",
  "mylocation",
  "mycurentlocation",
  "location",
]);

/** Letters only, consecutive duplicates collapsed — "Where am iI" → whereami. */
function foldLocationAsk(text: string): string {
  if (text.length > LOCATION_ASK_MAX_LEN) return "";
  let out = "";
  let prev = "";
  const lower = text.toLowerCase();
  for (let i = 0; i < lower.length; i++) {
    const ch = lower[i]!;
    if (ch < "a" || ch > "z") continue;
    if (ch !== prev) {
      out += ch;
      prev = ch;
    }
  }
  return out;
}

function subjectWithoutProximity(cleaned: string): string {
  let subject = cleaned.trim();
  for (const pattern of PROXIMITY_PHRASES) {
    subject = subject.replace(pattern, " ");
  }
  return trimTrailing(subject.replace(/\s+/g, " ").trim(), (ch) => " ?.!".includes(ch));
}

export function isLocationQuestion(text: string): boolean {
  const cleaned = straightenApostrophes(collapseWs(text));
  if (!cleaned) return false;
  if (LOCATION_QUESTION.test(cleaned)) return true;
  return LOCATION_ASK_FOLDED.has(foldLocationAsk(cleaned));
}

export function isProximityQuery(text: string): boolean {
  const cleaned = text.trim();
  if (!cleaned) return false;
  if (nonGeographicNearest(cleaned)) return false;
  if (NEARBY_INTENT.test(cleaned)) return true;
  if (IMPLICIT_LOCAL.test(cleaned)) return true;
  return wordFollows(cleaned, "best", BEST_NEAR_WORDS) && cleaned.includes("?");
}

export function isDistanceQuery(text: string): boolean {
  const cleaned = text.trim();
  if (!cleaned) return false;
  if (!DISTANCE_INTENT.test(cleaned) && !tripHowManyPhrase(cleaned)) return false;
  if (MOTION_HOMEWORK.test(cleaned)) return false;
  if (TIMETABLE.test(cleaned) || UNIT_CONVERSION.test(cleaned)) return false;
  if (wordFollows(cleaned, "distance", ["between"], true) && !FROM_USER.test(cleaned)) return false;
  if (FIXED_DISTANCE_FROM.test(cleaned) && !FROM_USER.test(cleaned)) return false;
  return true;
}

/** Where the places ask starts (server `venue_place._ask_start`): "near me", "nearest", "where should we eat", "best". */
function askStart(text: string): number | null {
  const starts = [NEARBY_INTENT.exec(text), IMPLICIT_LOCAL.exec(text)].flatMap((found) => (found ? [found.index] : []));
  const best = /\bbest\b/i.exec(text);
  if (best && wordFollows(text, "best", BEST_NEAR_WORDS)) starts.push(best.index);
  return starts.length > 0 ? Math.min(...starts) : null;
}

/**
 * A places ask the user's own location answers (server `finds_places_near_the_user`). One
 * that says "in" a named place ("the best restaurants in Addis Ababa", "coffee near me in
 * Bole") is searched there, so the phone reads no GPS for it (`venuePlace`).
 */
export function findsPlacesNearTheUser(text: string): boolean {
  return isProximityQuery(text) && venuePlace(text, askStart(text)) === null;
}

/** Needs user GPS / profile location — nearby, distance, the weather here, or "where am I". */
export function isGeoQuery(text: string): boolean {
  return (
    findsPlacesNearTheUser(text) || isDistanceQuery(text) || isLocalWeatherQuery(text) || isLocationQuestion(text)
  );
}

export function isAmbiguousLocalPlacesQuery(text: string): boolean {
  const cleaned = text.trim();
  if (!isProximityQuery(cleaned)) return false;
  if (QUALIFIED_NEARBY.test(cleaned)) return false;
  const subject = subjectWithoutProximity(cleaned);
  if (!subject) return false;
  return AMBIGUOUS_NEARBY_SUBJECT.test(subject);
}
