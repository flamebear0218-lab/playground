import { describe, expect, it } from "vitest";
import { pageNumbers } from "./pages/LawLibrary";
import { answerText } from "./pages/LawPage";

describe("법령 답 복사 글", () => {
  it("질문·답·근거(날짜·주소)를 붙여 넣기 좋게", () => {
    const t = answerText("소비기한 표시?", {
      status: "answer", text: "날짜로 적습니다.", note: "", terms: [], cached: false, left: null, detail: false,
      detail_name: "Sonnet",
      used: [{ key: "law:1", kind: "법령", title: "식품위생법", label: "제10조", date: "2026.01.01", url: "https://x" }],
    });
    expect(t).toContain("Q. 소비기한 표시?");
    expect(t).toContain("A. 날짜로 적습니다.");
    expect(t).toContain("- 식품위생법 제10조 (2026.01.01) https://x");
  });
});

describe("자료실 쪽 번호", () => {
  it("지금 쪽이 들어 있는 10쪽 묶음을 보여 준다", () => {
    expect(pageNumbers(1, 3)).toEqual([1, 2, 3]);
    expect(pageNumbers(12, 25)).toEqual([11, 12, 13, 14, 15, 16, 17, 18, 19, 20]);
    expect(pageNumbers(21, 25)).toEqual([21, 22, 23, 24, 25]);
    expect(pageNumbers(1, 0)).toEqual([]);
  });
});
