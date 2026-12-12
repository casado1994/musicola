package com.musicola.app.data

import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * Tus artistas más escuchados (para «Tus mixes» del Inicio y de Android Auto) y tus búsquedas
 * recientes. Igual que la web: cada canción que suena suma a su artista; lo reciente pesa más
 * y cada favorita suma 2.
 */
object Discover {
    data class TopArtist(val name: String, val thumb: String)

    private val SPLIT = Regex("\\s*(?:,|&|\\sfeat\\.?\\s|\\sft\\.?\\s|\\sx\\s)\\s*", RegexOption.IGNORE_CASE)

    fun mainArtist(channel: String?): String {
        var s = (channel ?: "").replace(Regex("\\s*-\\s*Topic$", RegexOption.IGNORE_CASE), "")
            .replace(Regex("VEVO$", RegexOption.IGNORE_CASE), "")
            .replace(Regex("\\s+(Official|Oficial)$", RegexOption.IGNORE_CASE), "").trim()
        s = s.split(SPLIT).firstOrNull()?.trim().orEmpty()
        return if (s.length >= 2) s else ""
    }

    @Synchronized
    fun noteListen(prefs: SharedPreferences, t: Track) {
        val name = mainArtist(t.artist)
        if (name.isEmpty()) return
        val stats = runCatching { JSONObject(prefs.getString("artistStats", null) ?: "{}") }.getOrDefault(JSONObject())
        val k = name.lowercase()
        val prev = stats.optJSONObject(k)
        stats.put(k, JSONObject().put("name", name).put("n", (prev?.optInt("n") ?: 0) + 1)
            .put("last", System.currentTimeMillis()).put("thumb", t.thumb))
        if (stats.length() > 300) { // se olvidan los menos escuchados
            val keys = stats.keys().asSequence().toList().sortedBy { stats.optJSONObject(it)?.optInt("n") ?: 0 }
            keys.take(stats.length() - 300).forEach { stats.remove(it) }
        }
        prefs.edit().putString("artistStats", stats.toString()).apply()
    }

    fun topArtists(prefs: SharedPreferences, n: Int = 8): List<TopArtist> {
        val score = linkedMapOf<String, Triple<String, String, Double>>()
        val stats = runCatching { JSONObject(prefs.getString("artistStats", null) ?: "{}") }.getOrDefault(JSONObject())
        val now = System.currentTimeMillis()
        for (k in stats.keys()) {
            val a = stats.optJSONObject(k) ?: continue
            val days = (now - a.optLong("last")) / 86_400_000.0
            score[k] = Triple(a.optString("name"), a.optString("thumb"), a.optInt("n") * Math.pow(0.5, days / 30))
        }
        for (f in Track.listFromJson(prefs.getString("favs", null))) {
            val name = mainArtist(f.artist); if (name.isEmpty()) continue
            val k = name.lowercase()
            val cur = score[k]
            score[k] = Triple(cur?.first ?: name, cur?.second ?: f.thumb, (cur?.third ?: 0.0) + 2)
        }
        return score.values.filter { it.third > 0 }.sortedByDescending { it.third }.take(n)
            .map { TopArtist(it.first, it.second) }
    }

    // ---- Búsquedas recientes ----
    fun searches(prefs: SharedPreferences): List<String> = runCatching {
        val a = JSONArray(prefs.getString("searches", null) ?: "[]")
        (0 until a.length()).map { a.getString(it) }
    }.getOrDefault(emptyList())

    fun rememberSearch(prefs: SharedPreferences, q: String) {
        val t = q.trim()
        if (t.length < 2 || t.startsWith("http")) return
        val list = listOf(t) + searches(prefs).filterNot { it.equals(t, ignoreCase = true) }
        prefs.edit().putString("searches", JSONArray(list.take(15)).toString()).apply()
    }

    fun forgetSearch(prefs: SharedPreferences, q: String) {
        prefs.edit().putString("searches", JSONArray(searches(prefs).filterNot { it == q }).toString()).apply()
    }
}
