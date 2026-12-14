import { renderToReadableStream } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { IRichTextEditorProps } from "@plane/editor";
import type { SchemaField } from "@plane/ui";
import { useSchemaTransport } from "./record-form";

const state = vi.hoisted(() => ({ props: null as IRichTextEditorProps | null }));
vi.mock("@plane/editor", () => ({
  RichTextEditorWithRef: (props: IRichTextEditorProps) => {
    state.props = props;
    return <div data-color-picker={props.hideColorPicker ? "hidden" : "visible"} />;
  },
}));
vi.mock("./api", async () => ({
  ...(await vi.importActual<typeof import("./api")>("./api")),
  useEngineSlug: () => "test-workspace",
}));

describe("work description formatting", () => {
  it.each(["ticket", "task", "customers"])("scopes color controls to work descriptions, entity=%s", async (code) => {
    const changed = vi.fn();
    const content = "<p><strong>Existing description</strong></p>";
    function Probe() {
      const transport = useSchemaTransport(code);
      return transport.renderRichText({ code: "description", config: {} } as SchemaField, content, changed, false);
    }
    const stream = await renderToReadableStream(<Probe />);
    await stream.allReady;
    const html = await new Response(stream).text();
    expect(html).toContain(`data-color-picker="${code === "customers" ? "visible" : "hidden"}"`);
    expect(state.props?.value).toBe(content);
    expect(state.props?.editable).toBe(true);
    state.props?.onChange?.({}, "<p>Edited description</p>");
    expect(changed).toHaveBeenCalledWith("<p>Edited description</p>");
  });
});
