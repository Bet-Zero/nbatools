import { render, fireEvent } from "@testing-library/react";
import { expect, it } from "vitest";
import WideTable from "./WideTable";

it("keeps the whole sticky identity when a scrolling rank precedes it", () => {
  const view = render(
    <WideTable label="scores" owner={{}}>
      <table>
        <thead>
          <tr>
            {["Rank", "Player", "GP", "PPG", "APG"].map((label) => (
              <th key={label}>{label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>3</td>
            <th scope="row" style={{ position: "sticky" }}>
              Parker North
            </th>
          </tr>
        </tbody>
      </table>
    </WideTable>,
  );
  const pan = view.getByRole("region"),
    t = view.getByRole("table");
  Object.defineProperties(pan, {
    clientWidth: { value: 279 },
    scrollWidth: { value: 340 },
  });
  const bounds = (el: Element, left: number, right: number) => {
    Object.defineProperty(el, "offsetWidth", { value: right - left });
    el.getBoundingClientRect = () =>
      ({ left, right, width: right - left }) as DOMRect;
  };
  const name = view.getByRole("rowheader");
  const headers = view.getAllByRole("columnheader");
  function at(offset: number) {
    pan.scrollLeft = offset;
    const columns = [0, 27, 159, 194, 258, 340];
    for (const [i, h] of headers.entries())
      bounds(h, columns[i] - offset, columns[i + 1] - offset);
    bounds(name, Math.max(0, 27 - offset), Math.max(0, 27 - offset) + 132);
    fireEvent.scroll(pan);
    return t.style.getPropertyValue("--column-window").replace(/ +/g, " ");
  }
  expect(at(0)).toBe("polygon(0 0, 258px 0, 258px 100%, 0 100%)");
  expect(at(14)).toBe("polygon(0 0, 258px 0, 258px 100%, 0 100%)");
  expect(at(48)).toContain("180px 0, 180px 100%, 194px 100%");
});
