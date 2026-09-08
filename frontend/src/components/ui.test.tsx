import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { Segmented, SliderRow } from "./ui";
afterEach(cleanup);

function Example() {
  const [value, setValue] = useState("one");
  return <Segmented ariaLabel="Example" value={value} onChange={setValue} options={[{ value: "one", label: "One" }, { value: "two", label: "Two" }]} />;
}

describe("Segmented", () => {
  it("moves selection and focus with arrow keys", async () => {
    const user = userEvent.setup();
    render(<Example />);
    const one = screen.getByRole("radio", { name: "One" });
    const two = screen.getByRole("radio", { name: "Two" });
    one.focus();
    await user.keyboard("{ArrowRight}");
    expect(two).toHaveFocus();
    expect(two).toHaveAttribute("aria-checked", "true");
    expect(one).toHaveAttribute("tabindex", "-1");
  });
});

function SliderExample() {
  const [value, setValue] = useState(72);
  return <SliderRow label="Arabic size" value={value} min={36} max={140} onChange={setValue} />;
}

it("accepts exact numeric entry, clamps it and keeps the slider aligned", async () => {
  const user = userEvent.setup();
  render(<SliderExample />);
  const number = screen.getByRole("spinbutton", { name: "Arabic size value" });
  await user.clear(number);
  await user.type(number, "48{Enter}");
  expect(screen.getByRole("slider", { name: "Arabic size" })).toHaveValue("48");
  await user.clear(number);
  await user.type(number, "999{Enter}");
  expect(number).toHaveValue(140);
});

it("discards an unfinished numeric edit with Escape", async () => {
  const user = userEvent.setup();
  render(<SliderExample />);
  const number = screen.getByRole("spinbutton", { name: "Arabic size value" });
  await user.clear(number);
  await user.type(number, "40{Escape}");
  await user.tab();
  expect(number).toHaveValue(72);
  expect(screen.getByRole("slider", { name: "Arabic size" })).toHaveValue("72");
});
