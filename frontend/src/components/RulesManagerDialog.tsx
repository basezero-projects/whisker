import { useEffect, useMemo, useState } from "react";
import { ChevronDown, Plus, Sparkles, Wand2, X } from "lucide-react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { TagRule, TagWithCount } from "@/lib/types";
import { TagPill } from "./TagPill";
import { TagCombobox } from "./TagCombobox";
import { cn } from "@/lib/utils";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChanged?: () => void;
}

interface Starter {
  keyword: string;
  tag: string;
  domain: string;
}

// 10 starter suggestions across 5 domains.
const STARTERS: Starter[] = [
  { domain: "AI", keyword: "claude", tag: "Claude" },
  { domain: "AI", keyword: "openai", tag: "OpenAI" },
  { domain: "AI", keyword: "gpt", tag: "OpenAI" },
  { domain: "AI", keyword: "gemini", tag: "Gemini" },
  { domain: "Frontend", keyword: "react", tag: "React" },
  { domain: "Frontend", keyword: "next.js", tag: "Next.js" },
  { domain: "Frontend", keyword: "tailwind", tag: "Tailwind" },
  { domain: "Backend", keyword: "python", tag: "Python" },
  { domain: "Backend", keyword: "rust", tag: "Rust" },
  { domain: "Infrastructure", keyword: "cloudflare", tag: "Cloudflare" },
  { domain: "Infrastructure", keyword: "vercel", tag: "Vercel" },
];

export function RulesManagerDialog({ open, onOpenChange, onChanged }: Props) {
  const [rules, setRules] = useState<TagRule[]>([]);
  const [tags, setTags] = useState<TagWithCount[]>([]);
  const [keyword, setKeyword] = useState("");
  const [tagId, setTagId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<number>>(new Set());
  const [inlineKeyword, setInlineKeyword] = useState<Record<number, string>>({});
  const [lastAddedRuleId, setLastAddedRuleId] = useState<number | null>(null);

  const refresh = async () => {
    const [r, t] = await Promise.all([api.listTagRules(), api.listTags()]);
    setRules(r);
    setTags(t);
    return { rules: r, tags: t };
  };

  useEffect(() => {
    if (!open) {
      setLastAddedRuleId(null);
      return;
    }
    refresh().then(({ rules: r }) => {
      // Default collapsed state on open: collapse all if >=4 tag groups,
      // else auto-expand so the list doesn't look empty.
      const groupIds = Array.from(new Set(r.map((x) => x.tag_id)));
      if (groupIds.length >= 4) {
        setCollapsed(new Set(groupIds));
      } else {
        setCollapsed(new Set());
      }
    });
  }, [open]);

  // Group rules by tag_id.
  const grouped = useMemo(() => {
    const byTag = new Map<
      number,
      { tag_id: number; tag_name: string; rules: TagRule[] }
    >();
    for (const r of rules) {
      let g = byTag.get(r.tag_id);
      if (!g) {
        g = { tag_id: r.tag_id, tag_name: r.tag_name, rules: [] };
        byTag.set(r.tag_id, g);
      }
      g.rules.push(r);
    }
    // Sort groups by tag name; rules inside by keyword.
    const arr = Array.from(byTag.values()).sort((a, b) =>
      a.tag_name.localeCompare(b.tag_name)
    );
    for (const g of arr) {
      g.rules.sort((a, b) => a.keyword.localeCompare(b.keyword));
    }
    return arr;
  }, [rules]);

  const tagCount = grouped.length;

  // Existing (keyword, tag_id) pairs for dedup. Keyword normalized to lowercase.
  const existingPairs = useMemo(() => {
    const set = new Set<string>();
    const byTagName = new Map<string, number>();
    for (const t of tags) byTagName.set(t.name.toLowerCase(), t.id);
    for (const r of rules) {
      set.add(`${r.keyword.toLowerCase()}::${r.tag_id}`);
    }
    return { set, byTagName };
  }, [rules, tags]);

  const starterIsAlreadyAdded = (s: Starter): boolean => {
    const tid = existingPairs.byTagName.get(s.tag.toLowerCase());
    if (tid == null) return false;
    return existingPairs.set.has(`${s.keyword.toLowerCase()}::${tid}`);
  };

  const visibleStarters = STARTERS.filter((s) => !starterIsAlreadyAdded(s));
  const showStarters = rules.length < 5 && visibleStarters.length > 0;

  const toggleGroup = (tid: number) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(tid)) next.delete(tid);
      else next.add(tid);
      return next;
    });
  };

  const addRule = async () => {
    const kw = keyword.trim();
    if (!kw || tagId == null) return;
    setBusy(true);
    try {
      const created = await api.createTagRule(tagId, kw);
      setKeyword("");
      setTagId(null);
      await refresh();
      setLastAddedRuleId(created.id);
      onChanged?.();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const addInlineRule = async (tid: number) => {
    const kw = (inlineKeyword[tid] || "").trim();
    if (!kw) return;
    setBusy(true);
    try {
      const created = await api.createTagRule(tid, kw);
      setInlineKeyword((prev) => ({ ...prev, [tid]: "" }));
      await refresh();
      setLastAddedRuleId(created.id);
      onChanged?.();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const deleteRule = async (id: number) => {
    await api.deleteTagRule(id);
    if (lastAddedRuleId === id) setLastAddedRuleId(null);
    await refresh();
    onChanged?.();
  };

  const addStarter = async (s: Starter) => {
    if (busy) return;
    setBusy(true);
    try {
      let tid = existingPairs.byTagName.get(s.tag.toLowerCase());
      if (tid == null) {
        const created = await api.createTag(s.tag);
        tid = created.id;
      }
      const createdRule = await api.createTagRule(tid, s.keyword);
      await refresh();
      setLastAddedRuleId(createdRule.id);
      onChanged?.();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const applyAll = async () => {
    setBusy(true);
    try {
      const summary = await api.applyTagRulesToAll();
      toast.success(
        `Scanned ${summary.transcripts_scanned}, tagged ${summary.transcripts_tagged}, +${summary.tag_assignments_added} assignments`
      );
      setLastAddedRuleId(null);
      onChanged?.();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  // Group starters by domain in order of first appearance.
  const starterDomains = useMemo(() => {
    const out: Array<{ domain: string; items: Starter[] }> = [];
    for (const s of visibleStarters) {
      let bucket = out.find((b) => b.domain === s.domain);
      if (!bucket) {
        bucket = { domain: s.domain, items: [] };
        out.push(bucket);
      }
      bucket.items.push(s);
    }
    return out;
  }, [visibleStarters]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-bg-elevated border-border-hairline max-w-[640px] max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="text-fg">Auto-tag rules</DialogTitle>
          <DialogDescription className="text-[12px] text-fg-muted">
            Auto-tag any transcript whose title or body contains a keyword you
            set up here. Case-insensitive.
          </DialogDescription>
        </DialogHeader>

        {/* Starter suggestions (only when < 5 rules) */}
        {showStarters && (
          <div className="rounded-md border border-border-hairline bg-bg-elevated-2/50 p-3 space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-[0.08em] text-fg-subtle">
              <Sparkles className="w-3 h-3" />
              Suggestions
            </div>
            <div className="text-[11px] text-fg-muted">
              One-click starters to get you going. Click any to add it.
            </div>
            <div className="space-y-2">
              {starterDomains.map((d) => (
                <div key={d.domain} className="space-y-1">
                  <div className="text-[10px] uppercase tracking-[0.06em] text-fg-subtle">
                    {d.domain}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {d.items.map((s) => (
                      <button
                        key={`${s.keyword}-${s.tag}`}
                        type="button"
                        onClick={() => addStarter(s)}
                        disabled={busy}
                        className={cn(
                          "inline-flex items-center gap-1 h-6 px-2 rounded-full",
                          "bg-bg-elevated-2 border border-border-hairline text-[11px] text-fg-muted",
                          "hover:border-border-strong hover:text-fg transition-colors",
                          "disabled:opacity-60 disabled:cursor-not-allowed"
                        )}
                      >
                        <Plus className="w-2.5 h-2.5" />
                        <span className="font-mono">"{s.keyword}"</span>
                        <span className="text-fg-subtle">→</span>
                        <span>{s.tag}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Grouped rule cards */}
        <div className="space-y-2 max-h-[320px] overflow-y-auto pr-1">
          {grouped.length === 0 ? (
            <div className="text-[12px] text-fg-subtle py-2">
              No rules yet. Add one below or pick from the suggestions above.
            </div>
          ) : (
            grouped.map((g) => {
              const isCollapsed = collapsed.has(g.tag_id);
              const inlineVal = inlineKeyword[g.tag_id] || "";
              return (
                <div
                  key={g.tag_id}
                  className="rounded-md border border-border-hairline bg-bg-elevated-2/50"
                >
                  <button
                    type="button"
                    onClick={() => toggleGroup(g.tag_id)}
                    className="w-full flex items-center justify-between gap-2 px-3 py-2 hover:bg-[var(--surface-hover)] rounded-t-md"
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <TagPill name={g.tag_name} />
                      <span className="text-[11px] text-fg-subtle tabular-nums">
                        {g.rules.length} rule{g.rules.length === 1 ? "" : "s"}
                      </span>
                    </span>
                    <ChevronDown
                      className={cn(
                        "w-3.5 h-3.5 text-fg-subtle transition-transform",
                        !isCollapsed && "rotate-180"
                      )}
                    />
                  </button>
                  {!isCollapsed && (
                    <div className="px-3 pb-3 pt-1 space-y-2 border-t border-border-hairline">
                      <div className="flex flex-wrap gap-1.5 pt-2">
                        {g.rules.map((r) => (
                          <span
                            key={r.id}
                            className={cn(
                              "inline-flex items-center gap-1 h-6 pl-2 pr-1 rounded-full",
                              "bg-bg-elevated-2 border border-border-hairline text-[11px] text-fg",
                              lastAddedRuleId === r.id &&
                                "border-border-strong"
                            )}
                          >
                            <span className="font-mono truncate max-w-[180px]">
                              {r.keyword}
                            </span>
                            <button
                              type="button"
                              onClick={() => deleteRule(r.id)}
                              className="inline-flex items-center justify-center w-4 h-4 rounded text-fg-subtle hover:text-danger"
                              aria-label={`Delete rule ${r.keyword}`}
                            >
                              <X className="w-2.5 h-2.5" />
                            </button>
                          </span>
                        ))}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Input
                          value={inlineVal}
                          onChange={(e) =>
                            setInlineKeyword((prev) => ({
                              ...prev,
                              [g.tag_id]: e.target.value,
                            }))
                          }
                          onKeyDown={(e) => {
                            if (e.key === "Enter") addInlineRule(g.tag_id);
                          }}
                          placeholder="+ Add keyword"
                          className="h-7 bg-bg-base border-border-hairline text-[12px] flex-1"
                          disabled={busy}
                        />
                        <Button
                          type="button"
                          onClick={() => addInlineRule(g.tag_id)}
                          disabled={busy || !inlineVal.trim()}
                          variant="outline"
                          className="h-7 px-2 bg-bg-elevated-2 border-border-hairline text-fg text-[11px]"
                        >
                          <Plus className="w-3 h-3" />
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>

        {/* Inline apply prompt after a new rule is added */}
        {lastAddedRuleId != null && (
          <div className="flex items-center justify-between gap-2 rounded-md bg-bg-elevated-2/70 border border-border-hairline px-3 py-2 text-[11px]">
            <span className="text-fg-muted">
              Apply this rule to existing transcripts?
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={applyAll}
                disabled={busy}
                className="text-fg underline-offset-2 hover:underline disabled:opacity-60"
              >
                Apply now
              </button>
              <button
                type="button"
                onClick={() => setLastAddedRuleId(null)}
                className="text-fg-subtle hover:text-fg"
                aria-label="Dismiss"
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          </div>
        )}

        {/* Add new rule card */}
        <div className="border-t border-border-hairline pt-3 space-y-2">
          <div className="flex items-baseline justify-between gap-2 flex-wrap">
            <div className="text-[12px] font-semibold text-fg">Add new rule</div>
            <div className="text-[11px] text-fg-muted">
              Any transcript that mentions this keyword will be auto-tagged.
            </div>
          </div>
          <div className="space-y-2">
            <div className="space-y-1">
              <label className="text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
                Keyword
              </label>
              <Input
                placeholder='e.g. react, claude code, security'
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") addRule();
                }}
                className="h-8 bg-bg-elevated-2 border-border-hairline text-[13px]"
                disabled={busy}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] uppercase tracking-[0.08em] text-fg-subtle">
                Tag
              </label>
              <div className="flex items-center gap-2">
                <div className="flex-1">
                  <TagCombobox
                    value={tagId}
                    onChange={setTagId}
                    onCreateNew={async (name) => {
                      const created = await api.createTag(name);
                      const fresh = await api.listTags();
                      setTags(fresh);
                      return created;
                    }}
                    tags={tags}
                    disabled={busy}
                  />
                </div>
                <Button
                  onClick={addRule}
                  disabled={busy || !keyword.trim() || tagId == null}
                  className="h-8 px-3 bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
                >
                  Add rule
                </Button>
              </div>
            </div>
          </div>
        </div>

        <div className="border-t border-border-hairline pt-3 flex items-center justify-between gap-2">
          <div className="text-[11px] text-fg-subtle">
            {rules.length} rule{rules.length === 1 ? "" : "s"} across {tagCount}{" "}
            tag{tagCount === 1 ? "" : "s"}
          </div>
          <Button
            variant="outline"
            onClick={applyAll}
            disabled={busy || rules.length === 0}
            className="h-8 px-3 bg-bg-elevated-2 border-border-hairline text-fg"
          >
            <Wand2 className="w-3.5 h-3.5 mr-1.5" />
            Apply to existing transcripts
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
