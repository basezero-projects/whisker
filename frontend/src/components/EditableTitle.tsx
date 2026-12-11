import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Pencil } from "lucide-react";
import { cn } from "@/lib/utils";

interface Props {
  value: string;
  onSave: (next: string) => Promise<void> | void;
  placeholder?: string;
  className?: string;
}

export function EditableTitle({ value, onSave, placeholder, className }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const [saving, setSaving] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!editing) setDraft(value);
  }, [value, editing]);

  useEffect(() => {
    if (!editing) return;
    const el = inputRef.current;
    if (!el) return;
    el.focus();
    el.select();
  }, [editing]);

  useLayoutEffect(() => {
    if (!editing) return;
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [editing, draft]);

  const commit = async () => {
    const next = draft.trim();
    if (!next || next === value.trim()) {
      setEditing(false);
      setDraft(value);
      return;
    }
    setSaving(true);
    try {
      await onSave(next);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  const cancel = () => {
    setDraft(value);
    setEditing(false);
  };

  if (editing) {
    return (
      <textarea
        ref={inputRef}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            commit();
          }
          if (e.key === "Escape") {
            e.preventDefault();
            cancel();
          }
        }}
        onBlur={commit}
        disabled={saving}
        rows={1}
        placeholder={placeholder}
        className={cn(
          "block w-full resize-none bg-transparent border-0 p-0 m-0 text-fg outline-none break-all overflow-hidden",
          "ring-1 ring-border-hairline focus:ring-border-strong rounded-sm",
          className
        )}
      />
    );
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => setEditing(true)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          setEditing(true);
        }
      }}
      title="Click to rename"
      className={cn(
        "group relative flex items-start gap-2 cursor-text break-all",
        className
      )}
    >
      <span className="flex-1">
        {value || <span className="text-fg-subtle italic">{placeholder || "Untitled"}</span>}
      </span>
      <Pencil className="w-3.5 h-3.5 mt-[0.35em] text-fg-subtle opacity-0 group-hover:opacity-100 shrink-0" />
    </div>
  );
}
