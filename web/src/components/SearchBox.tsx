// 자동완성 검색칸
// - 글자를 칠 때마다 서버에 묻지 않고, 한 번 받아 둔 목록에서 브라우저가 바로 거른다 → 지연 없음.
// - 쉼표로 여러 단어를 쓰면 '마지막 단어'에 대해서만 추천한다.
// - 엔터: 친 글자 그대로 검색 (↑↓로 추천을 골랐으면 그 말로). 목록을 누르면 그 말로 바뀌고 바로 검색.
// - 오른쪽 ✕: 한 번에 지우기.
import { useEffect, useRef, useState } from "react";
import { loadVocab } from "../api";
import { lastPart, suggest } from "../lib";

type Props = {
  value: string;
  onSubmit: (v: string) => void;
  onChange?: (v: string) => void; // 칠 때마다 지금 글 (바깥 '검색' 버튼용)
  vocab?: { name: string; version: string } | null;
  label?: string;
  placeholder?: string;
  autoFocus?: boolean;
};

export function SearchBox({ value, onSubmit, onChange, vocab, label = "검색어", placeholder, autoFocus }: Props) {
  const [text, setText] = useState(value);
  const [items, setItems] = useState<string[]>([]);
  const [on, setOn] = useState(-1);
  const [open, setOpen] = useState(false);
  const committed = useRef(value);
  const input = useRef<HTMLInputElement>(null);

  // 바깥에서 값이 바뀌면(초기화·다른 화면에서 넘어옴) 칸도 바꾼다
  useEffect(() => {
    committed.current = value;
    setText(value);
  }, [value]);

  const submit = (v: string) => {
    setOpen(false);
    committed.current = v;
    onSubmit(v);
  };

  const refresh = async (v: string) => {
    const part = lastPart(v)[1].trim();
    if (!vocab || !part) {
      setItems([]);
      setOpen(false);
      return;
    }
    const words = await loadVocab(vocab.name, vocab.version);
    if (input.current && input.current.value !== v) return; // 그사이 더 쳤으면 버린다
    const list = suggest(words, part);
    setItems(list);
    setOn(-1);
    setOpen(list.length > 0);
  };

  const pick = (w: string) => {
    const [head] = lastPart(text);
    const v = (head ? head + " " : "") + w;
    setText(v);
    submit(v);
  };

  const part = lastPart(text)[1].trim();

  return (
    <div className={"sb" + (open ? " open" : "")}>
      <input
        ref={input}
        value={text}
        aria-label={label}
        placeholder={placeholder}
        autoFocus={autoFocus}
        autoComplete="off"
        onChange={(e) => {
          setText(e.target.value);
          onChange?.(e.target.value);
          refresh(e.target.value);
        }}
        onFocus={() => text && refresh(text)}
        onBlur={() =>
          setTimeout(() => {
            setOpen(false);
            if (input.current && input.current.value !== committed.current) submit(input.current.value);
          }, 150)
        }
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return; // 한글 조합 중인 엔터는 무시
          if (e.key === "ArrowDown" && items.length) {
            setOn((on + 1) % items.length);
            setOpen(true);
            e.preventDefault();
          } else if (e.key === "ArrowUp" && items.length) {
            setOn((on - 1 + items.length) % items.length);
            e.preventDefault();
          } else if (e.key === "Enter") {
            e.preventDefault();
            if (open && on >= 0) pick(items[on]);
            else submit(text);
          } else if (e.key === "Escape") setOpen(false);
        }}
      />
      {text && (
        <button
          type="button"
          className="x"
          aria-label="지우기"
          onMouseDown={(e) => {
            e.preventDefault();
            setText("");
            setItems([]);
            submit("");
            input.current?.focus();
          }}
        >
          ✕
        </button>
      )}
      {open && (
        <ul role="listbox">
          {items.map((w, i) => {
            const j = w.toLowerCase().indexOf(part.toLowerCase());
            return (
              <li
                key={w}
                className={i === on ? "on" : ""}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(w);
                }}
              >
                {j >= 0 && part ? (
                  <>
                    {w.slice(0, j)}
                    <b>{w.slice(j, j + part.length)}</b>
                    {w.slice(j + part.length)}
                  </>
                ) : (
                  w
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
