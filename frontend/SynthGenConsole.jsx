import { useEffect, useMemo, useState } from "react";

/* ============================================================
   SYNTHGEN CONSOLE — schema-driven UI for the two-layer
   synthetic data framework.

   WIRING TO THE FASTAPI BACKEND:
   1. Set API_BASE to your server, e.g. "http://localhost:8000"
   2. Flip USE_BACKEND to true.
   The component then loads /api/schema (instead of the embedded
   copy below), calls /api/preview for the live panel, and
   /api/generate + /api/jobs/{id} for real jobs.
   With USE_BACKEND=false it runs fully standalone (demo mode).
   ============================================================ */
const API_BASE = "http://localhost:8000";
const USE_BACKEND = false;

const LOCALES = {
  en: { name: "English", locales: { en_US: "US (MM/DD, $, ZIP)", en_GB: "UK (DD/MM, postcodes SW1A 1AA)", en_IN: "India (lakh, Rs., PIN)", en_AU: "Australia", en_CA: "Canada (postal A1A 1A1)" } },
  es: { name: "Spanish", locales: { es_ES: "Spain (vosotros)", es_MX: "Mexico (ustedes)" } },
  pt: { name: "Portuguese", locales: { pt_PT: "Portugal (XXXX-XXX)", pt_BR: "Brazil (voce, CEP)" } },
  de: { name: "German", locales: { de_DE: "Germany (Sie/du)", de_AT: "Austria", de_CH: "Switzerland (no eszett)" } },
  fr: { name: "French", locales: { fr_FR: "France", fr_CA: "Quebec (postal A1A 1A1)" } },
  it: { name: "Italian", locales: { it_IT: "Italy (Lei/tu, CAP)" } },
  pl: { name: "Polish", locales: { pl_PL: "Poland (Pan/Pani, XX-XXX)" } },
  th: { name: "Thai", locales: { th_TH: "Thailand (no spaces, polite particles)" } },
  vi: { name: "Vietnamese", locales: { vi_VN: "Vietnam (diacritics dropped in chat)" } },
  hi: { name: "Hindi", locales: { hi_IN: "Devanagari", hi_Latn: "Hinglish (Latin script chat)" } },
  ru: { name: "Russian", locales: { ru_RU: "Cyrillic (ty/vy, ul./d./kv.)" } },
  id: { name: "Indonesian", locales: { id_ID: "Indonesia (Bpk./Ibu, RT/RW)" } },
  ar: { name: "Arabic", locales: { ar_MSA: "Modern Standard (formal, RTL)", ar_EG: "Egyptian (chat dominant)", ar_SA: "Gulf (Fri-Sat weekend)", ar_LEV: "Levantine" } },
  ko: { name: "Korean", locales: { ko_KR: "Hangul (speech levels, dual address systems)" } },
  zh: { name: "Chinese", locales: { zh_CN: "Simplified (mainland)", zh_HK: "Traditional + Cantonese", zh_TW: "Traditional (Taiwan)" } },
  ja: { name: "Japanese", locales: { ja_JP: "keigo, block addresses" } },
  nl: { name: "Dutch", locales: { nl_NL: "Netherlands (1234 AB)" } },
  sv: { name: "Swedish", locales: { sv_SE: "Sweden (du default)" } },
  tr: { name: "Turkish", locales: { tr_TR: "Turkey (siz/sen, dotted/dotless i)" } },
  ro: { name: "Romanian", locales: { ro_RO: "Romania (diacritics dropped in chat)" } },
};

/* ---- Embedded mirror of backend /api/schema (demo mode) ---- */
const EMBEDDED_SCHEMA = {
  uvl_axes: {
    source_channel: { label: "Source channel", type: "multi_select", values: {
      sms: "an SMS on a phone (sender IDs like VM-HDFCBK)",
      messenger_chat: "the locale's dominant messenger (WhatsApp/WeChat/LINE/KakaoTalk/Telegram)",
      social_post: "a public social post (hashtags, mentions)",
      blog: "a paragraph from a personal blog",
      news_article: "a sentence from a news article",
      email: "an email body (greeting/sign-off possible)",
      review: "a product/place review",
      voice_transcript: "an ASR transcript (fillers, no punctuation)" } },
    register: { label: "Register / style", type: "multi_select", values: {
      formal: "formal, grammatically complete",
      informal: "informal but clean",
      colloquial: "colloquial with slang",
      professional: "professional/business tone" } },
    dialect_locale: { label: "Language / locale", type: "multi_select", registry: true,
      values: Object.fromEntries(Object.values(LOCALES).flatMap((l) => Object.entries(l.locales))) },
    noise_profile: { label: "Noise profile", type: "multi_select", values: {
      clean: "clean text, no errors",
      typos: "realistic typos / autocorrect",
      abbreviations: "heavy abbreviation (pls, tmrw, b4)",
      missing_spaces: "joined words, missing spaces",
      all_caps: "ALL CAPS / erratic casing" } },
    structure: { label: "Structure", type: "multi_select", values: {
      fragment: "a fragment", single_sentence: "exactly one sentence",
      multi_sentence: "2-4 sentences", list_like: "list-like layout",
      forwarded: "forwarded message with header cruft" } },
    persona: { label: "Sender persona", type: "multi_select", values: {
      brand_official: "bank/brand/government sender", friend: "friend or family",
      stranger: "unknown individual", marketer: "promotional sender" } },
  },
  plugins: [
    { id: "address_extraction", name: "Address Extraction (NER)",
      description: "Field spans + derived full ADDRESS span (contiguous grouping, deterministic) for two-stage detect-then-parse training. Grounded in real skeletons + fabricated house numbers.",
      output_type: "ner",
      labels: ["HOUSE_NO","BUILDING","STREET","LANDMARK","LOCALITY","CITY","REGION_STATE","POSTAL_CODE","FLOOR"],
      task_axes: {
        locale_format: { label: "Address format convention", type: "multi_select",
          locale_scoped: true, values: {} },
        mandatory_fields: { label: "Mandatory fields", type: "multi_select", values: {
          LOCALITY: "a locality/area name", CITY: "a city name",
          POSTAL_CODE: "postal code valid for the locale (PIN/ZIP/kode pos)",
          STREET: "a street/road name", HOUSE_NO: "a house/door number" } },
        optional_fields: { label: "Optional universal fields (locale units like KORPUS/KECAMATAN come from the locale profile)",
          type: "multi_select", values: {
          LANDMARK: "a landmark reference", BUILDING: "an apartment/building name",
          FLOOR: "a floor/flat/unit qualifier", REGION_STATE: "state/province/region" } },
        address_style: { label: "Address style", type: "multi_select", values: {
          postal_formal: "formally written postal address",
          conversational: "given conversationally in a message",
          landmark_relative: "anchored on landmarks, not street names",
          incomplete: "partial, fields deliberately missing" } },
        region_focus: { label: "Region focus", type: "text",
          hint: "e.g. Bengaluru, coastal Andhra, Jakarta" } } },
    { id: "event_datetime", name: "Event & Date-Time (NER)",
      description: "Event mentions with date/time spans + ISO-8601 normalization.",
      output_type: "ner",
      labels: ["EVENT","DATE","TIME","DATE_RANGE","TIME_RANGE","RECURRENCE","RELATIVE_DATE","DURATION"],
      task_axes: {
        datetime_formats: { label: "Date/time formats", type: "multi_select", values: {
          numeric: "numeric (05-03-2026, 5/3/26)", written: "written (5th March, Mar 5)",
          relative: "relative (tomorrow, next Friday, in 2 weeks)",
          time_12h: "12-hour times (3.45 pm)", time_24h: "24-hour (15:45, 0930 hrs)",
          ranges: "ranges (10am-1pm, 3rd to 7th June)",
          recurring: "recurring (every Monday, alternate Saturdays)",
          festival_anchored: "festival anchored (day after Diwali)" } },
        event_kinds: { label: "Event kinds", type: "multi_select", values: {
          meeting: "meetings/calls", delivery: "deliveries/appointments",
          social: "weddings, parties, functions", travel: "flights, trains, check-ins",
          payment: "payment due dates" } },
        reference_anchoring: { label: "Reference anchoring", type: "single_select", values: {
          absolute: "resolvable without context",
          relative_to_ref: "needs the reference date", mixed: "a mix of both" } },
        reference_date: { label: "Reference date", type: "text", hint: "e.g. 2026-07-03" } } },
    { id: "message_classification", name: "Message Classification",
      description: "Single-label classification of mobile messages.",
      output_type: "classification",
      labels: ["transactional","otp","promotional","reminder","personal","delivery","travel","spam"],
      task_axes: {
        target_classes: { label: "Classes to generate", type: "multi_select", values: {
          transactional: "bank/payment notifications", otp: "OTP / verification codes",
          promotional: "offers, sales", reminder: "bill/appointment reminders",
          personal: "person-to-person", delivery: "shipping updates",
          travel: "tickets, PNR, check-in", spam: "scams, phishing" } },
        difficulty: { label: "Difficulty mix", type: "multi_select", values: {
          prototypical: "clear canonical members", boundary: "near a confusable class",
          hard_negative: "looks like the confusable class but is not" } },
        confusable_pairs: { label: "Confusable pairs to stress", type: "text",
          hint: "e.g. promotional vs spam, reminder vs transactional" } } },
    { id: "keyphrase_extraction", name: "Keyphrase Extraction",
      description: "Inverted: keyphrases sampled first, text written around them.",
      output_type: "keyphrase", labels: ["KEYPHRASE"],
      task_axes: {
        domain_vocab: { label: "Domain vocabulary", type: "multi_select", values: {
          tech: "technology, apps, devices", finance: "banking, payments",
          health: "health, fitness", travel: "destinations, bookings",
          food: "restaurants, recipes, orders" } },
        phrases_per_text: { label: "Keyphrases per text", type: "single_select", values: {
          low: "1-2 keyphrases", medium: "3-4 keyphrases", high: "5-6 keyphrases" } },
        phrase_shape: { label: "Phrase shape", type: "multi_select", values: {
          unigram: "single-word", bigram_trigram: "2-3 word phrases",
          named: "named entities as keyphrases" } } } },
    { id: "poi_extraction", name: "POI Extraction (NER)",
      description: "Atomic place-name spans, grounded in a reviewed inventory of REAL places for the region.",
      output_type: "ner", labels: ["POI"],
      task_axes: {
        place_types: { label: "Place types to cover", type: "multi_select", values: {
          transit: "stations, airports, metro stops", food_drink: "restaurants, cafes",
          shopping: "malls, markets, bazaars", leisure: "parks, zoos, cinemas, stadiums",
          worship: "temples, mosques, churches", civic: "hospitals, schools, banks",
          lodging: "hotels, resorts", landmark: "monuments, famous buildings" } },
        name_style: { label: "Name style", type: "multi_select", values: {
          official: "full official name (Nehru Zoological Park)",
          colloquial: "what locals say (zoo park, MG Road)",
          abbreviated: "acronyms (KIA, CP)",
          transliterated: "native name in Latin script with spelling variation",
          chain_branch: "chain + branch (Starbucks Koramangala)" } },
        ambiguity: { label: "Boundary cases", type: "multi_select", values: {
          poi_only: "clean single-POI mention",
          poi_plus_address_fragment: "Phoenix Mall, Whitefield Main Road - only the POI span labeled",
          poi_vs_org: "meet me at Infosys - the campus as a place",
          poi_vs_person: "near Gandhi statue - place named after a person",
          multiple_pois: "from Majestic to Lalbagh",
          zero_poi_negative: "no POI, but tempting lookalikes" } },
        region_focus: { label: "Region focus", type: "text",
          hint: "grounds POI names - e.g. Bengaluru, Jakarta, Moscow" } } },
    { id: "pos_tagging", name: "POS Tagging (silver)",
      description: "Text generated via the matrix; tags from a real UD tagger (Stanza), not the LLM. silver_source flagged on every sample.",
      output_type: "classification", labels: [],
      task_axes: {
        syntactic_focus: { label: "Syntactic phenomena", type: "multi_select", values: {
          questions: "interrogatives", imperatives: "commands", negation: "negated clauses",
          numbers_units: "numerals, currencies", proper_noun_heavy: "many names",
          code_mixed_switches: "intra-sentence switches (flagged for adjudication)" } },
        sentence_length: { label: "Sentence length", type: "multi_select", values: {
          short: "under 8 tokens", medium: "8-20 tokens", long: "20+ tokens" } } } },
  ],
};

/* ---- Prompt composer: mirror of backend prompt_composer.py ---- */
function composePrompt(plugin, cell, freeText, n, extraAnns = []) {
  const uvl = [], task = [];
  cell.forEach(({ axis, key, hint }) =>
    (axis.startsWith("task.") ? task : uvl).push(`- ${axis}: ${key} -> ${hint}`));
  const annLines = extraAnns.filter((a) => a.name.trim()).map((a) =>
    `Additionally include field '${a.name}' ${a.scope === "entity" ? "in EVERY entity object" : "at the top level of every item"}: ${a.instruction}`);
  return [
    "You generate realistic text samples for NLP training data.",
    `TASK: ${plugin.name} - ${plugin.description}`,
    "WRITE EACH SAMPLE AS (universal variation spec):\n" + uvl.join("\n"),
    "TASK-SPECIFIC SPEC:\n" + (task.length ? task.join("\n") : "- (defaults)"),
    plugin.labels?.length ? `LABEL SET: ${JSON.stringify(plugin.labels)}` : "",
    freeText.trim() ? "CLIENT INSTRUCTIONS (follow exactly):\n" + freeText : "",
    "RULES:\n- No two samples may share sentence structure or opening words.\n" +
    "- Avoid stock LLM patterns (generic names, round numbers, repeated phrasing).\n" +
    "- Each sample must plausibly appear in the specified channel in real life.",
    `Output a JSON array only.${annLines.length ? "\n" + annLines.join("\n") : ""} Generate exactly ${n} samples.`,
  ].filter(Boolean).join("\n\n");
}

/* ---- Demo generation results ---- */
const DEMO_SAMPLES = {
  ner: [
    { text: "bhaiya courier waala bola pkg tmrw 5.30 pm tak aayega", ents: [["tmrw","RELATIVE_DATE"],["5.30 pm","TIME"]] },
    { text: "EMI of Rs.4,500 due on 05-08-2026, pay before 11:59 PM", ents: [["05-08-2026","DATE"],["11:59 PM","TIME"]] },
    { text: "pelli muhurtham next Friday morning 9 gantalaki fix ayindi", ents: [["next Friday","RELATIVE_DATE"],["9 gantalaki","TIME"]] },
  ],
  classification: [
    { text: "Your OTP for txn of Rs.2,499 is 481916. Valid 10 mins.", label: "otp" },
    { text: "FLAT 60% OFF this wknd only!! T&C apply", label: "promotional" },
    { text: "Congratulations! You won 25 lakh lottery, click bit.ly/...", label: "spam" },
  ],
  keyphrase: [
    { text: "booked flight tickets to Goa, web check-in opens 48 hrs before departure", ents: [["flight tickets","KEYPHRASE"],["web check-in","KEYPHRASE"]] },
  ],
};

/* ---- tiny UI atoms ---- */
function Chip({ active, onClick, children, title }) {
  return (
    <button type="button" title={title} onClick={onClick}
      className={"sg-chip" + (active ? " sg-chip-on" : "")}>{children}</button>
  );
}

function LocaleAxis({ axisKey, spec, selection, setSelection }) {
  const [lang, setLang] = useState("en");
  const vals = selection.values || [];
  const toggle = (k) => setSelection(axisKey, { ...selection,
    values: vals.includes(k) ? vals.filter((v) => v !== k) : [...vals, k] });
  return (
    <div className="mb-4">
      <div className="sg-axis-label">{spec.label}
        <span className="sg-axis-count">{vals.length ? `${vals.length} selected` : "pick language, then locales"}</span>
      </div>
      <div className="flex gap-1.5 items-start flex-wrap">
        <select className="sg-input" style={{ width: 150 }} value={lang}
          onChange={(e) => setLang(e.target.value)}>
          {Object.entries(LOCALES).map(([k, l]) => (
            <option key={k} value={k}>{l.name}</option>))}
        </select>
        <div className="flex flex-wrap gap-1.5 pt-1">
          {Object.entries(LOCALES[lang].locales).map(([k, hint]) => (
            <Chip key={k} active={vals.includes(k)} onClick={() => toggle(k)} title={hint}>{k}</Chip>))}
        </div>
      </div>
      {vals.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mt-1.5">
          {vals.map((k) => (
            <button key={k} type="button" className="sg-chip sg-chip-on" onClick={() => toggle(k)}
              title="click to remove">{k} {"\u00d7"}</button>))}
        </div>
      )}
      <button type="button" className="sg-chip sg-chip-add mt-1.5"
        onClick={() => { const k = window.prompt("locale code (e.g. te_IN):"); if (k) toggle(k.trim()); }}>
        + add your own
      </button>
    </div>
  );
}

function AxisBlock({ axisKey, spec, selection, setSelection }) {
  if (spec.registry) return <LocaleAxis axisKey={axisKey} spec={spec}
    selection={selection} setSelection={setSelection} />;
  if (spec.type === "text") {
    return (
      <div className="mb-4">
        <div className="sg-axis-label">{spec.label}</div>
        <input className="sg-input" placeholder={spec.hint || ""}
          value={selection.text || ""}
          onChange={(e) => setSelection(axisKey, { ...selection, text: e.target.value })} />
      </div>
    );
  }
  const single = spec.type === "single_select";
  const vals = selection.values || [];
  const custom = selection.custom || [];
  const [adding, setAdding] = useState(false);
  const [ck, setCk] = useState("");
  const [ch, setCh] = useState("");
  const toggle = (k) => {
    let next;
    if (single) next = vals.includes(k) ? [] : [k];
    else next = vals.includes(k) ? vals.filter((v) => v !== k) : [...vals, k];
    setSelection(axisKey, { ...selection, values: next });
  };
  const addCustom = () => {
    const key = ck.trim();
    if (!key) return;
    setSelection(axisKey, { ...selection,
      custom: [...custom.filter((c) => c.key !== key), { key, hint: ch.trim() || key }] });
    setCk(""); setCh(""); setAdding(false);
  };
  const removeCustom = (key) =>
    setSelection(axisKey, { ...selection, custom: custom.filter((c) => c.key !== key) });
  const nSel = vals.length + custom.length;
  return (
    <div className="mb-4">
      <div className="sg-axis-label">
        {spec.label}
        <span className="sg-axis-count">{nSel ? `${nSel} selected` : single ? "pick one" : "off = not varied"}</span>
      </div>
      {spec.locale_scoped && !Object.keys(spec.values).length && !custom.length && (
        <div className="sg-mono mb-1" style={{ fontSize: 10, color: "#B07A15" }}>
          locale-scoped — values come from the locale profile: enter a locale below
          and "propose nuances" (india_urban means nothing for ru)
        </div>
      )}
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(spec.values).map(([k, hint]) => (
          <Chip key={k} active={vals.includes(k)} onClick={() => toggle(k)} title={hint}>{k}</Chip>
        ))}
        {custom.map((c) => (
          <button key={c.key} type="button" className="sg-chip sg-chip-custom" title={c.hint}
            onClick={() => removeCustom(c.key)}>{c.key} ×</button>
        ))}
        <button type="button" className="sg-chip sg-chip-add" onClick={() => setAdding(!adding)}>
          + add your own
        </button>
      </div>
      {adding && (
        <div className="mt-2 p-2 rounded" style={{ background: "#FBF6EA", border: "1px dashed #E3A32B" }}>
          <input className="sg-input mb-1" placeholder={`value name, e.g. ${single ? "my_option" : "voice_note_caption"}`}
            value={ck} onChange={(e) => setCk(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addCustom()} />
          <input className="sg-input mb-1" placeholder="prompt hint: how should the generator interpret it?"
            value={ch} onChange={(e) => setCh(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addCustom()} />
          <button type="button" className="sg-chip sg-chip-on" onClick={addCustom}>add to matrix</button>
        </div>
      )}
    </div>
  );
}

function HighlightedText({ text, ents }) {
  if (!ents?.length) return <span>{text}</span>;
  const parts = []; let cursor = 0;
  const sorted = ents.map(([span, label]) => ({ span, label, i: text.indexOf(span) }))
    .filter((e) => e.i >= 0).sort((a, b) => a.i - b.i);
  sorted.forEach(({ span, label, i }, idx) => {
    if (i > cursor) parts.push(<span key={"t" + idx}>{text.slice(cursor, i)}</span>);
    parts.push(<mark key={"m" + idx} className="sg-ent">{span}<sup>{label}</sup></mark>);
    cursor = i + span.length;
  });
  if (cursor < text.length) parts.push(<span key="tail">{text.slice(cursor)}</span>);
  return <span>{parts}</span>;
}

/* ============================ MAIN ============================ */
export default function SynthGenConsole() {
  const [schema, setSchema] = useState(EMBEDDED_SCHEMA);
  const [pluginId, setPluginId] = useState(EMBEDDED_SCHEMA.plugins[1].id);
  const [uvlSel, setUvlSel] = useState({
    source_channel: { values: ["sms", "messenger_chat"] },
    register: { values: ["informal"] },
    dialect_locale: { values: ["en_IN", "hi_Latn"] },
    noise_profile: { values: ["clean", "typos"] },
  });
  const [taskSel, setTaskSel] = useState({
    datetime_formats: { values: ["relative", "time_12h"] },
    event_kinds: { values: ["delivery"] },
    reference_date: { text: "2026-07-03" },
  });
  const [nuance, setNuance] = useState("");
  const [extraLabels, setExtraLabels] = useState("");
  const [extraAnns, setExtraAnns] = useState([]);   // {name, instruction, scope}
  const [targetSamples, setTargetSamples] = useState("");
  const [entityCap, setEntityCap] = useState(5);
  const [localeInput, setLocaleInput] = useState("");
  const [profile, setProfile] = useState(null);   // {locale,status,axis_values,extra_labels,notes,review_flags,checked}

  const DEMO_PROFILE = (locale) => ({
    plugin_id: pluginId, locale, status: "draft", confidence: "medium",
    axis_values: { locale_format: [
      { key: `${locale}_rural_hierarchy`, hint: "rural administrative hierarchy for this locale, smallest unit first" },
      { key: `${locale}_honorific_prefix`, hint: "recipient line with locale honorifics (e.g. Bpk./Ibu, Shri/Smt)" }]},
    extra_labels: ["ADMIN_UNIT"],
    notes: [`Use authentic ${locale} abbreviations and native-script/Latin spelling variation.`],
    review_flags: ["native speaker should verify hierarchy ordering", "check honorific frequency in real addresses"],
  });

  async function proposeLocale() {
    if (!localeInput.trim()) return;
    if (USE_BACKEND) {
      const p = await fetch(`${API_BASE}/api/locale_profile/${pluginId}/${localeInput.trim()}`).then((r) => r.json());
      setProfile({ ...p, checked: initChecks(p) });
    } else {
      const p = DEMO_PROFILE(localeInput.trim());
      setProfile({ ...p, checked: initChecks(p) });
    }
  }
  const initChecks = (p) => {
    const c = {};
    Object.entries(p.axis_values || {}).forEach(([ax, vals]) =>
      vals.forEach((v) => { c[`${ax}:${v.key}`] = true; }));
    (p.extra_labels || []).forEach((l) => { c[`label:${l}`] = true; });
    (p.notes || []).forEach((_, i) => { c[`note:${i}`] = true; });
    return c;
  };
  async function applyProfile() {
    if (!profile) return;
    const edited = { axis_values: {}, extra_labels: [], notes: [] };
    Object.entries(profile.axis_values || {}).forEach(([ax, vals]) => {
      const kept = vals.filter((v) => profile.checked[`${ax}:${v.key}`]);
      if (kept.length) edited.axis_values[ax] = kept;
    });
    edited.extra_labels = (profile.extra_labels || []).filter((l) => profile.checked[`label:${l}`]);
    edited.notes = (profile.notes || []).filter((_, i) => profile.checked[`note:${i}`]);
    if (USE_BACKEND) {
      await fetch(`${API_BASE}/api/locale_profile/${pluginId}/${profile.locale}/approve`,
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(edited) });
    }
    // reflect locally: profile values land as custom chips (amber), labels & notes merge
    const nextTask = { ...taskSel };
    Object.entries(edited.axis_values).forEach(([ax, vals]) => {
      const sel = nextTask[ax] || {};
      const have = new Set((sel.custom || []).map((c) => c.key));
      nextTask[ax] = { ...sel, custom: [...(sel.custom || []),
        ...vals.filter((v) => !have.has(v.key))] };
    });
    setTaskSel(nextTask);
    if (edited.extra_labels.length)
      setExtraLabels([...new Set([...extraLabels.split(",").map((s) => s.trim()).filter(Boolean),
        ...edited.extra_labels])].join(", "));
    if (edited.notes.length) setNuance((nuance + "\n" + edited.notes.join("\n")).trim());
    setProfile({ ...profile, status: "approved" });
  }
  const [perCell, setPerCell] = useState(6);
  const [maxCells, setMaxCells] = useState(60);
  const [showPrompt, setShowPrompt] = useState(false);
  const [job, setJob] = useState(null);

  useEffect(() => {
    if (!USE_BACKEND) return;
    fetch(`${API_BASE}/api/schema`).then((r) => r.json()).then(setSchema).catch(() => {});
  }, []);

  const plugin = schema.plugins.find((p) => p.id === pluginId);

  useEffect(() => { setTaskSel({}); setJob(null); setExtraLabels(""); setProfile(null); }, [pluginId]);

  /* plugin view with user's extra labels merged in (mirrors backend) */
  const effPlugin = useMemo(() => {
    if (!plugin) return plugin;
    const extras = extraLabels.split(",").map((s) => s.trim()).filter(Boolean);
    if (!extras.length) return plugin;
    return { ...plugin, labels: [...plugin.labels, ...extras.filter((e) => !plugin.labels.includes(e))] };
  }, [plugin, extraLabels]);

  /* live matrix math — mirror of backend preview() */
  const matrix = useMemo(() => {
    const axes = [];
    const withCustom = (sel, spec) => [
      ...(sel.values || []).map((k) => ({ key: k, hint: spec.values[k] })),
      ...(sel.custom || []).map((c) => ({ key: c.key, hint: c.hint || c.key })),
    ];
    Object.entries(uvlSel).forEach(([axis, sel]) => {
      const spec = schema.uvl_axes[axis];
      if (!spec) return;
      const opts = withCustom(sel, spec);
      if (opts.length) axes.push({ axis, opts });
    });
    Object.entries(taskSel).forEach(([axis, sel]) => {
      const spec = plugin?.task_axes?.[axis];
      if (!spec) return;
      if (spec.type === "text") {
        if (sel.text?.trim()) axes.push({ axis: "task." + axis, opts: [{ key: sel.text.trim(), hint: sel.text.trim() }] });
      } else {
        const opts = withCustom(sel, spec);
        if (opts.length) axes.push({ axis: "task." + axis, opts });
      }
    });
    const total = axes.reduce((acc, a) => acc * a.opts.length, 1);
    const sampled = Math.min(total, maxCells);
    const firstCell = axes.map((a) => ({ axis: a.axis, key: a.opts[0].key, hint: a.opts[0].hint }));
    return { axes, total, sampled, firstCell };
  }, [uvlSel, taskSel, plugin, schema, maxCells]);

  const target = parseInt(targetSamples, 10) || 0;
  const effPerCell = target
    ? Math.max(1, Math.min(20, Math.ceil((target * 1.3) / Math.max(1, matrix.sampled))))
    : perCell;
  const estSamples = target || matrix.sampled * perCell;

  const samplePrompt = useMemo(
    () => (effPlugin && matrix.firstCell.length
      ? composePrompt(effPlugin, matrix.firstCell, nuance, effPerCell, extraAnns) : ""),
    [effPlugin, matrix, nuance, effPerCell, extraAnns]);

  async function generate() {
    if (USE_BACKEND) {
      const body = { plugin_id: pluginId, uvl_selection: uvlSel, task_selection: taskSel,
        free_text_nuance: nuance, samples_per_cell: perCell, max_cells: maxCells,
        extra_labels: extraLabels.split(",").map((s) => s.trim()).filter(Boolean),
        extra_annotations: extraAnns.filter((a) => a.name.trim()),
        target_samples: target || null, entity_value_cap: entityCap,
        run_critic: true };
      const r = await fetch(`${API_BASE}/api/generate`, { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((x) => x.json());
      setJob({ id: r.job_id, state: "running", samples: [] });
      const poll = setInterval(async () => {
        const st = await fetch(`${API_BASE}/api/jobs/${r.job_id}`).then((x) => x.json());
        if (st.state === "done" || st.state === "failed") {
          clearInterval(poll);
          const samples = await fetch(`${API_BASE}/api/jobs/${r.job_id}/samples`).then((x) => x.json());
          setJob({ id: r.job_id, state: st.state, accepted: st.accepted,
            rejected: st.rejected, samples });
        }
      }, 1200);
      return;
    }
    /* demo mode */
    setJob({ id: "demo", state: "running", samples: [] });
    setTimeout(() => {
      const pool = DEMO_SAMPLES[plugin.output_type] || DEMO_SAMPLES.ner;
      setJob({ id: "demo", state: "done",
        accepted: estSamples, rejected: Math.round(estSamples * 0.12),
        samples: pool });
    }, 900);
  }

  const dots = Math.min(matrix.sampled, 240);

  return (
    <div className="sg-root min-h-screen">
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;700&family=IBM+Plex+Mono:wght@400;500&display=swap');
        .sg-root{background:#EDF1ED;color:#16211B;font-family:'Space Grotesk',system-ui,sans-serif;}
        .sg-mono{font-family:'IBM Plex Mono',monospace;}
        .sg-panel{background:#FFFFFF;border:1px solid #D6DDD6;border-radius:10px;}
        .sg-chip{font-family:'IBM Plex Mono',monospace;font-size:11px;padding:4px 9px;border-radius:999px;
          border:1px solid #C4CEC5;background:#F7F9F7;color:#3E4C43;cursor:pointer;transition:all .12s;}
        .sg-chip:hover{border-color:#14655A;color:#14655A;}
        .sg-chip-on{background:#14655A;border-color:#14655A;color:#F2F7F4;}
        .sg-chip-custom{background:#FBF6EA;border-color:#E3A32B;color:#8A5F0C;}
        .sg-chip-add{border-style:dashed;color:#8A968D;background:transparent;}
        .sg-chip-add:hover{border-color:#E3A32B;color:#B07A15;}
        .sg-axis-label{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;
          color:#415047;margin-bottom:6px;display:flex;justify-content:space-between;align-items:baseline;}
        .sg-axis-count{font-family:'IBM Plex Mono',monospace;font-size:10px;font-weight:400;
          text-transform:none;letter-spacing:0;color:#8A968D;}
        .sg-input{width:100%;font-family:'IBM Plex Mono',monospace;font-size:12px;padding:8px 10px;
          border:1px solid #C4CEC5;border-radius:8px;background:#F7F9F7;color:#16211B;outline:none;}
        .sg-input:focus{border-color:#14655A;box-shadow:0 0 0 2px rgba(20,101,90,.15);}
        .sg-ent{background:#FBEED3;border-bottom:2px solid #E3A32B;border-radius:2px;padding:0 2px;}
        .sg-ent sup{font-family:'IBM Plex Mono',monospace;font-size:8px;color:#9A6E12;margin-left:2px;}
        .sg-dot{width:7px;height:7px;border-radius:2px;background:#14655A;opacity:.85;}
        .sg-dot-over{background:#E3A32B;}
        .sg-cta{background:#16211B;color:#F2F7F4;font-weight:700;border-radius:10px;padding:12px;
          width:100%;letter-spacing:.03em;transition:background .15s;}
        .sg-cta:hover{background:#14655A;}
        .sg-plug{border:1px solid #D6DDD6;border-radius:10px;padding:10px 12px;cursor:pointer;
          background:#FFF;transition:all .12s;text-align:left;width:100%;}
        .sg-plug:hover{border-color:#14655A;}
        .sg-plug-on{border-color:#14655A;box-shadow:inset 3px 0 0 #14655A;background:#F4FAF8;}
        button:focus-visible,.sg-input:focus-visible{outline:2px solid #14655A;outline-offset:2px;}
        @media (prefers-reduced-motion: reduce){*{transition:none!important;}}
      `}</style>

      {/* header */}
      <header className="px-5 py-4 flex items-baseline justify-between" style={{ borderBottom: "1px solid #D6DDD6" }}>
        <div className="flex items-baseline gap-3">
          <span className="text-xl font-bold tracking-tight">SYNTHGEN</span>
          <span className="sg-mono text-xs" style={{ color: "#66756B" }}>
            UVL (common layer) × task plugin → coverage matrix
          </span>
        </div>
        <span className="sg-mono text-xs" style={{ color: USE_BACKEND ? "#14655A" : "#B07A15" }}>
          {USE_BACKEND ? "● live backend" : "● demo mode — set USE_BACKEND=true to wire FastAPI"}
        </span>
      </header>

      <main className="p-4 grid gap-4 lg:grid-cols-[220px_1fr_360px]">
        {/* LEFT: task plugins */}
        <section>
          <div className="sg-axis-label mb-2">Task plugin</div>
          <div className="flex flex-col gap-2">
            {schema.plugins.map((p) => (
              <button key={p.id} className={"sg-plug" + (p.id === pluginId ? " sg-plug-on" : "")}
                onClick={() => setPluginId(p.id)}>
                <div className="text-sm font-bold">{p.name}</div>
                <div className="sg-mono mt-1" style={{ fontSize: 10, color: "#66756B" }}>{p.description}</div>
              </button>
            ))}
          </div>
          <p className="sg-mono mt-3" style={{ fontSize: 10, color: "#8A968D" }}>
            New task = one YAML in plugins/. This panel and the task form render from it.
          </p>
        </section>

        {/* MIDDLE: schema-rendered form */}
        <section className="sg-panel p-4">
          <div className="text-sm font-bold mb-3" style={{ color: "#14655A" }}>
            LAYER 1 · Universal variation (shared by every task)
          </div>
          {Object.entries(schema.uvl_axes).map(([k, spec]) => (
            <AxisBlock key={k} axisKey={k} spec={spec} selection={uvlSel[k] || {}}
              setSelection={(a, v) => setUvlSel({ ...uvlSel, [a]: v })} />
          ))}

          <div className="text-sm font-bold mb-3 mt-6" style={{ color: "#14655A" }}>
            LAYER 2 · {plugin.name} — task nuance
          </div>
          {Object.entries(plugin.task_axes).map(([k, spec]) => (
            <AxisBlock key={pluginId + k} axisKey={k} spec={spec} selection={taskSel[k] || {}}
              setSelection={(a, v) => setTaskSel({ ...taskSel, [a]: v })} />
          ))}

          {plugin.labels?.length > 0 && (
            <div className="mb-4">
              <div className="sg-axis-label">Additional labels <span className="sg-axis-count">beyond {plugin.labels.length} in schema — comma separated</span></div>
              <input className="sg-input" placeholder="e.g. GATE_NO, TOWER, WING"
                value={extraLabels} onChange={(e) => setExtraLabels(e.target.value)} />
            </div>
          )}

          <div className="sg-axis-label mt-4">Annotations <span className="sg-axis-count">what's produced + anything extra you need</span></div>
          <div className="sg-mono mb-2 p-2 rounded" style={{ fontSize: 10, background: "#F4FAF8", border: "1px solid #D6E5DE", color: "#3E5A50" }}>
            already annotated: {plugin.output_type === "ner" ? "every entity span + offsets + label" +
              (pluginId === "event_datetime" ? " + ISO-8601 normalized value" : "")
              : plugin.output_type === "classification" ? "single label per text"
              : "keyphrases verbatim in text"}. Critic rejects samples with missed annotations.
          </div>
          {extraAnns.map((a, i) => (
            <div key={i} className="grid grid-cols-[1fr_2fr_auto_auto] gap-1.5 mb-1.5">
              <input className="sg-input" placeholder="field name, e.g. intent" value={a.name}
                onChange={(e) => setExtraAnns(extraAnns.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} />
              <input className="sg-input" placeholder="instruction, e.g. one of: inform, request, confirm" value={a.instruction}
                onChange={(e) => setExtraAnns(extraAnns.map((x, j) => j === i ? { ...x, instruction: e.target.value } : x))} />
              <select className="sg-input" value={a.scope} style={{ width: 100 }}
                onChange={(e) => setExtraAnns(extraAnns.map((x, j) => j === i ? { ...x, scope: e.target.value } : x))}>
                <option value="sample">per sample</option>
                <option value="entity">per entity</option>
              </select>
              <button type="button" className="sg-chip" onClick={() => setExtraAnns(extraAnns.filter((_, j) => j !== i))}>×</button>
            </div>
          ))}
          <button type="button" className="sg-chip sg-chip-add mb-4"
            onClick={() => setExtraAnns([...extraAnns, { name: "", instruction: "", scope: "sample" }])}>
            + add annotation field
          </button>

          <div className="text-sm font-bold mb-2 mt-6" style={{ color: "#14655A" }}>
            Locale expansion <span className="sg-axis-count" style={{ fontWeight: 400 }}>propose once → review → freeze → reuse</span>
          </div>
          <div className="flex gap-1.5 mb-2">
            <input className="sg-input" placeholder="locale, e.g. id, ta, mr, vi"
              value={localeInput} onChange={(e) => setLocaleInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && proposeLocale()} style={{ maxWidth: 200 }} />
            <button type="button" className="sg-chip" onClick={proposeLocale}>propose nuances</button>
          </div>
          {profile && (
            <div className="p-2 rounded mb-4" style={{ background: "#FBF6EA", border: "1px solid #E3A32B" }}>
              <div className="sg-mono mb-1" style={{ fontSize: 10, color: "#8A5F0C" }}>
                {profile.locale} · {profile.status} · confidence: {profile.confidence || "—"} —
                review before applying; unticked items are excluded
              </div>
              {Object.entries(profile.axis_values || {}).map(([ax, vals]) => vals.map((v) => (
                <label key={ax + v.key} className="flex items-start gap-2 text-xs mb-1">
                  <input type="checkbox" checked={!!profile.checked[`${ax}:${v.key}`]}
                    onChange={(e) => setProfile({ ...profile, checked: { ...profile.checked, [`${ax}:${v.key}`]: e.target.checked } })} />
                  <span><b className="sg-mono">{ax} · {v.key}</b> — {v.hint}</span>
                </label>
              )))}
              {(profile.extra_labels || []).map((l) => (
                <label key={l} className="flex items-start gap-2 text-xs mb-1">
                  <input type="checkbox" checked={!!profile.checked[`label:${l}`]}
                    onChange={(e) => setProfile({ ...profile, checked: { ...profile.checked, [`label:${l}`]: e.target.checked } })} />
                  <span>extra label: <b className="sg-mono">{l}</b></span>
                </label>
              ))}
              {(profile.notes || []).map((n, i) => (
                <label key={i} className="flex items-start gap-2 text-xs mb-1">
                  <input type="checkbox" checked={!!profile.checked[`note:${i}`]}
                    onChange={(e) => setProfile({ ...profile, checked: { ...profile.checked, [`note:${i}`]: e.target.checked } })} />
                  <span>prompt note: {n}</span>
                </label>
              ))}
              {(profile.review_flags || []).length > 0 && (
                <div className="sg-mono mt-1" style={{ fontSize: 10, color: "#B05012" }}>
                  ⚑ native-speaker checks: {profile.review_flags.join(" · ")}
                </div>
              )}
              {profile.status !== "approved" ? (
                <button type="button" className="sg-chip sg-chip-on mt-1" onClick={applyProfile}>
                  approve & apply to matrix
                </button>
              ) : (
                <div className="sg-mono mt-1" style={{ fontSize: 10, color: "#14655A" }}>
                  ✓ frozen — future jobs for this locale reuse this exact profile
                </div>
              )}
            </div>
          )}

          <div className="sg-axis-label mt-2">Free-text nuance (injected verbatim into every prompt)</div>
          <textarea className="sg-input" rows={3} value={nuance}
            placeholder="e.g. cover 'day after tomorrow', Telugu festival anchors, avoid US date order"
            onChange={(e) => setNuance(e.target.value)} />

          <div className="grid grid-cols-2 gap-3 mt-4">
            <label className="block col-span-2">
              <span className="sg-axis-label">Target dataset size <span className="sg-axis-count">job stops exactly here; oversamples ~30% to absorb rejects/dups</span></span>
              <input type="number" min={1} className="sg-input" value={targetSamples}
                placeholder="e.g. 2000 — leave empty to size by samples/cell"
                onChange={(e) => setTargetSamples(e.target.value)} />
            </label>
            <label className="block">
              <span className="sg-axis-label">Samples / cell</span>
              <input type="number" min={1} max={20} className="sg-input"
                value={target ? effPerCell : perCell} disabled={!!target}
                title={target ? "derived from target size" : ""}
                onChange={(e) => setPerCell(+e.target.value || 1)} />
            </label>
            <label className="block">
              <span className="sg-axis-label">Max cells (sampled)</span>
              <input type="number" min={1} max={500} className="sg-input" value={maxCells}
                onChange={(e) => setMaxCells(+e.target.value || 1)} />
            </label>
            <label className="block col-span-2">
              <span className="sg-axis-label">Entity repeat cap <span className="sg-axis-count">same surface form per label; 1 = hard entity dedup (test sets)</span></span>
              <input type="number" min={1} max={50} className="sg-input" value={entityCap}
                onChange={(e) => setEntityCap(+e.target.value || 1)} />
            </label>
          </div>
        </section>

        {/* RIGHT: live coverage panel */}
        <section className="flex flex-col gap-4">
          <div className="sg-panel p-4">
            <div className="sg-axis-label">Coverage matrix</div>
            <div className="flex items-end gap-2">
              <span className="text-4xl font-bold" style={{ color: "#14655A" }}>{matrix.total.toLocaleString()}</span>
              <span className="sg-mono text-xs pb-1.5" style={{ color: "#66756B" }}>
                cells · {matrix.sampled} sampled · {target ? `target ${target.toLocaleString()}` : `≈${(matrix.sampled * perCell).toLocaleString()}`} samples
              </span>
            </div>
            <div className="flex flex-wrap gap-1 mt-3" aria-hidden="true">
              {Array.from({ length: dots }).map((_, i) => (
                <span key={i} className={"sg-dot" + (matrix.total > maxCells && i >= dots - 8 ? " sg-dot-over" : "")} />
              ))}
            </div>
            <div className="mt-3 sg-mono" style={{ fontSize: 10, color: "#66756B" }}>
              {matrix.axes.map((a) => `${a.axis}(${a.opts.length})`).join(" × ") || "select axis values to build the matrix"}
            </div>
          </div>

          <div className="sg-panel p-4">
            <button className="sg-axis-label w-full text-left" onClick={() => setShowPrompt(!showPrompt)}>
              Composed prompt · cell #1 {showPrompt ? "▾" : "▸"}
            </button>
            {showPrompt && (
              <pre className="sg-mono mt-2 p-2 rounded overflow-auto"
                style={{ fontSize: 10, background: "#16211B", color: "#CFE3D8", maxHeight: 260, whiteSpace: "pre-wrap" }}>
                {samplePrompt || "—"}
              </pre>
            )}
          </div>

          <button className="sg-cta" onClick={generate}
            disabled={!matrix.firstCell.length || job?.state === "running"}>
            {job?.state === "running" ? "Generating…" : "Generate dataset"}
          </button>

          {job?.state === "done" && (
            <div className="sg-panel p-4">
              <div className="sg-axis-label">
                Results <span className="sg-axis-count">{job.accepted} accepted · {job.rejected} rejected (validators · dedup: exact/template/entity-cap · critic)</span>
              </div>
              <div className="flex flex-col gap-2 mt-1">
                {job.samples.map((s, i) => (
                  <div key={i} className="p-2 rounded" style={{ background: "#F7F9F7", border: "1px solid #E2E8E2" }}>
                    <div className="text-sm leading-relaxed">
                      {"label" in s
                        ? (<><span>{s.text}</span>{" "}<span className="sg-mono" style={{ fontSize: 10, color: "#14655A" }}>→ {s.label}</span></>)
                        : <HighlightedText text={s.text} ents={s.ents || (s.annotation?.entities || []).map((e) => [e.span, e.label])} />}
                    </div>
                  </div>
                ))}
              </div>
              <p className="sg-mono mt-2" style={{ fontSize: 10, color: "#8A968D" }}>
                Full JSONL with per-sample cell metadata written server-side (backend/data/&lt;job&gt;.jsonl).
              </p>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
