import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

interface Props {
  initial: string;
  onSave: (text: string) => Promise<void> | void;
  onCancel: () => void;
}

export function EditView({ initial, onSave, onCancel }: Props) {
  const [value, setValue] = useState(initial);
  const [saving, setSaving] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    ref.current?.focus();
  }, []);

  const handleSave = async () => {
    if (saving) return;
    setSaving(true);
    try {
      await onSave(value);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3">
      <Textarea
        ref={ref}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        disabled={saving}
        className="min-h-[400px] w-full p-4 font-mono text-[13px] leading-[1.6] bg-bg-elevated-2 border-border-strong resize-y"
      />
      <div className="flex gap-2">
        <Button
          onClick={() => void handleSave()}
          disabled={saving}
          className="bg-fg-brightest text-[#0a0a0a] hover:bg-fg-muted font-semibold"
        >
          {saving ? "Saving..." : "Save"}
        </Button>
        <Button
          variant="outline"
          onClick={onCancel}
          disabled={saving}
          className="bg-bg-elevated-2 border-border-hairline text-fg"
        >
          Cancel
        </Button>
      </div>
    </div>
  );
}
