// 정답지 시험: 화면 쪽 계산 (npm test)
import { describe, expect, it } from "vitest";
import { lastPart, looksLikeQuestion, normalize, spans, suggest } from "./lib";

describe("normalize", () => {
  it("띄어쓰기·대소문자·칸 경계를 무시한다", () => {
    expect(normalize("비타민 C")).toBe("비타민c");
    expect(normalize("|2009-80|")).toBe("2009-80");
  });
});

describe("spans (찾은 말 칠하기)", () => {
  it("띄어쓰기가 달라도 찾는다", () => {
    expect(spans("비타민 C 함유", ["비타민C"])).toEqual([[0, 5]]);
  });
  it("겹치는 자리는 하나로 합친다", () => {
    expect(spans("홍삼농축액", ["홍삼", "삼농축"])).toEqual([[0, 4]]);
  });
  it("특수문자가 든 말도 안전하게 찾는다", () => {
    expect(spans("A&B (주)", ["(주)"])).toEqual([[4, 7]]);
    expect(spans("abc", ["."])).toEqual([]);
  });
});

describe("suggest (자동완성)", () => {
  const words: [string, string][] = ["비타민 C", "비타민 D", "종합비타민", "홍삼"].map((w) => [
    w,
    w.toLowerCase().replace(/\s+/g, ""),
  ]);
  it("앞이 맞는 말이 먼저, 그다음 중간에 든 말", () => {
    expect(suggest(words, "비타민")).toEqual(["비타민 C", "비타민 D", "종합비타민"]);
  });
  it("친 말과 똑같은 말은 추천하지 않는다", () => {
    expect(suggest(words, "홍 삼")).toEqual([]);
  });
});

describe("lastPart", () => {
  it("쉼표 뒤 마지막 단어만 추천 대상", () => {
    expect(lastPart("홍삼, 비타")).toEqual(["홍삼,", " 비타"]);
    expect(lastPart("홍삼")).toEqual(["", "홍삼"]);
  });
});

describe("looksLikeQuestion (서버와 같은 규칙)", () => {
  it("문장 질문만 AI가 바로 답한다", () => {
    expect(looksLikeQuestion("비타민D 1일 섭취량이 얼마야?")).toBe(true);
    expect(looksLikeQuestion("홍삼")).toBe(false);
    expect(looksLikeQuestion("홍삼, 피로")).toBe(false);
  });
});
