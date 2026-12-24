"use client";

import { Handle, Position, ReactFlow, ReactFlowProvider, useReactFlow, type NodeProps } from "@xyflow/react";
import { useEffect, useMemo, useRef, useState } from "react";

import { frame, picture, type Card } from "@/lib/picture";
import type { Step, Story } from "@/lib/types";

function CardNode({ data }: NodeProps<Card>) {
  const { title, line, look, tone, dashed } = data;
  return (
    <div className={["node", look, tone ? `key ${tone}` : "", dashed ? "none" : ""].join(" ")}>
      <b>{title}</b>
      {line}
      <Handle id="left" type="target" position={Position.Left} />
      <Handle id="right" type="source" position={Position.Right} />
      <Handle id="up" type="target" position={Position.Top} />
      <Handle id="down" type="source" position={Position.Bottom} />
      <Handle id="side" type={title === "Check" ? "source" : "target"} position={Position.Right} style={{ top: "75%" }} />
    </div>
  );
}

const types = { card: CardNode };

function Picture({ story, all, done }: { story: Story; all: Step[]; done: Step[] }) {
  const { nodes, edges } = useMemo(() => picture(story, all, done), [story, all, done]);
  const flow = useReactFlow();
  const [ready, setReady] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const now = done.at(-1)?.step ?? "read";

  useEffect(() => {
    if (!ready || !box.current) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const see = () => {
      const wide = box.current?.clientWidth ?? 0;
      const tall = box.current?.clientHeight ?? 0;
      if (!wide || !tall) return;
      const narrow = wide < 700; // a phone shows the part being worked on, and the camera moves along with the case
      const r = frame(nodes, narrow ? now : undefined);
      const zoom = Math.min((wide - 28) / r.width, (tall - 24) / r.height, narrow ? 1.1 : 1.05);
      const x = wide / 2 - (r.x + r.width / 2) * zoom;
      const y = tall / 2 - (r.y + r.height / 2) * zoom;
      void flow.setViewport({ x, y, zoom }, { duration: still ? 0 : 450 });
    };
    see();
    const watch = new ResizeObserver(see);
    watch.observe(box.current);
    return () => watch.disconnect();
  }, [ready, now, flow, nodes]);

  return (
    <div className="canvas" ref={box} role="img" aria-label="How this case moves from the message to the outcome. The same steps are written out below.">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={types}
        onInit={() => setReady(true)}
        minZoom={0.3}
        panOnDrag={false}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        preventScrolling={false}
        nodesConnectable={false}
        elementsSelectable={false}
      />
    </div>
  );
}

export function Flow(props: { story: Story; all: Step[]; done: Step[] }) {
  return (
    <ReactFlowProvider>
      <Picture {...props} />
    </ReactFlowProvider>
  );
}
