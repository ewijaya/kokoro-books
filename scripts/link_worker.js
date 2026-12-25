// Tracked redirect for shared audiobooks. KV keys:
//   link:<slug>                 {"url": ..., "title": ...}
//   count:<slug>:<human|bot>    total taps
//   day:<slug>:<YYYY-MM-DD>     human taps that day
// Link-preview bots (WhatsApp fetches every link it shows) are counted apart.
const BOT = /whatsapp|facebookexternalhit|facebot|telegrambot|twitterbot|slackbot|discordbot|linkedinbot|skypeuripreview|googlebot|bingbot|bot\b|crawler|spider|preview/i;

export default {
  async fetch(request, env, ctx) {
    const slug = new URL(request.url).pathname.slice(1).toLowerCase();
    if (!/^[a-z0-9-]{1,80}$/.test(slug)) return new Response("Not found", { status: 404 });
    const link = await env.LINKS.get(`link:${slug}`, "json");
    if (!link) return new Response("Not found", { status: 404 });
    const kind = BOT.test(request.headers.get("user-agent") || "") ? "bot" : "human";
    const bump = async (key) =>
      env.LINKS.put(key, String((parseInt(await env.LINKS.get(key)) || 0) + 1));
    ctx.waitUntil(Promise.all([
      bump(`count:${slug}:${kind}`),
      kind === "human" ? bump(`day:${slug}:${new Date().toISOString().slice(0, 10)}`) : null,
    ]));
    return Response.redirect(link.url, 302);
  },
};
