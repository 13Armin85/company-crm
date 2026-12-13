import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { OverdueTicketInfo } from "./deadline-actions";

describe("overdue ticket information", () => {
  it("shows the human ticket number and subject instead of an internal identifier", () => {
    const ticket = {
      id: "82c90ccc-26ff-45c8-a6e4-3d94b7f04d1d",
      number: "TT12345",
      title: "بررسی تأخیر تیکت",
    };
    const html = renderToStaticMarkup(<OverdueTicketInfo ticket={ticket} />);
    expect(html).toContain("شماره تیکت");
    expect(html).toContain("TT12345");
    expect(html).toContain("موضوع تیکت");
    expect(html).toContain(ticket.title);
    expect(html).not.toContain(ticket.id);
  });
});
