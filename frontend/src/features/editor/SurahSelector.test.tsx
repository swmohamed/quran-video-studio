import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { filterSurahs, SurahSelector } from "./SurahSelector";
import type { SurahMeta } from "../../types";

const surahs: SurahMeta[] = [
  { number: 1, englishName: "Al-Faatiha", arabicName: "سُورَةُ ٱلْفَاتِحَةِ", englishNameTranslation: "The Opening", ayahCount: 7, revelationType: "Meccan" },
  { number: 89, englishName: "Al-Fajr", arabicName: "سُورَةُ ٱلْفَجْرِ", englishNameTranslation: "The Dawn", ayahCount: 30, revelationType: "Meccan" },
];
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it.each(["الفجر", "ٱلْفَجْرِ", "Al-Fajr", "al fajr", "89", "٨٩", "۸۹"])("finds Al-Fajr with %s", (term) => {
  expect(filterSurahs(surahs, term).map((s) => s.number)).toEqual([89]);
});

it("keeps the selection unchanged while searching and commits with Enter", async () => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const change = vi.fn();
  const user = userEvent.setup();
  render(<SurahSelector surahs={surahs} value={1} onChange={change} />);
  const input = screen.getByRole("combobox", { name: "Surah" });
  await user.click(input);
  await user.type(input, "الفجر");
  expect(change).not.toHaveBeenCalled();
  expect(screen.getAllByRole("option")).toHaveLength(1);
  await user.keyboard("{Enter}");
  expect(change).toHaveBeenCalledWith(89);
  expect(input).toHaveFocus();
  expect(input).toHaveAttribute("aria-expanded", "false");
});

it("handles no matches and Escape without modifying the selected Surah", async () => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const change = vi.fn();
  const user = userEvent.setup();
  render(<SurahSelector surahs={surahs} value={89} onChange={change} />);
  const input = screen.getByRole("combobox", { name: "Surah" });
  await user.click(input);
  await user.type(input, "999");
  expect(screen.getByRole("status")).toHaveTextContent("No matching Surah");
  await user.keyboard("{Enter}{Escape}");
  expect(change).not.toHaveBeenCalled();
  expect(input).toHaveValue("89. Al-Fajr");
});

it("does not reset the ayah range when the current Surah is chosen again", async () => {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  const change = vi.fn();
  const user = userEvent.setup();
  render(<SurahSelector surahs={surahs} value={89} onChange={change} />);
  await user.click(screen.getByRole("combobox", { name: "Surah" }));
  await user.keyboard("89{Enter}");
  expect(change).not.toHaveBeenCalled();
});
