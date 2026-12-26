const paths = {
  pin: "M8 3h8M9 3v6l-4 6h14l-4-6V3M12 15v7",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v6h16v-6",
  copy: "M8 8h12v13H8zM4 16V3h12",
  player: "M16.5 7a4.5 4.5 0 1 1-9 0 4.5 4.5 0 1 1 9 0M5 22v-2q0-5 7-5t7 5v2",
  team: "M12 2 3 5v6q0 6 9 11 9-5 9-11V5Z",
  leaders: "M2 21h20M4 21V9h5v12M9 9V4h6v17m0-9h5v9",
  forward: "M9 5l7 7-7 7",
  expand: "M6 18 18 6M7 6h11v11",
  tick: "M4 12l5 5L20 6",
  sliders:
    "M2 6h3m5 0h12M10 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M2 17h12m5 0h3M19 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0",
  bars: "M5 20v-8m7 8V4m7 16v-5",
  ball: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M5 5l14 14M5 19 19 5M2 10q8 0 8-8M14 22q0-8 8-8",
  submit: "M4 12h16m-7-7 7 7-7 7",
  fill: "M19 19 5 5m0 12V5h12",
  recent: "M3 10a9 9 0 1 1 2 8m-2-8V4m0 6h6m3-3v5l3 2",
  clear: "M6 6l12 12m0-12L6 18",
  bookmark: "M6 4q0-1 1-1h10q1 0 1 1v17l-6-4-6 4Z",
  share: "M12 15V3m-5 5 5-5 5 5M6 11H4v10h16V11h-2",
  edit: "M4 16 16 4q2-2 4 0 2 2 0 4L8 20l-5 1ZM14 6l4 4",
  search: "M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  preferences:
    "M2 6h11m6 0h3M19 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0M2 17h3m6 0h11M11 17a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  chart: "M3 3v18h19M6 15l5-6 4 4 6-8",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v6m0-10v.2",
  follow: "M3 5v10h17m-5-5 5 5-5 5",
  back: "M15 5l-7 7 7 7",
  down: "M5 9l7 7 7-7",
  up: "M5 15l7-7 7 7",
  more: "M4 12h.1M12 12h.1M20 12h.1",
};
export default function Icon({
  name,
  filled = false,
  size = 20,
}: {
  name: keyof typeof paths;
  filled?: boolean;
  size?: number;
}) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill={filled ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth={name === "more" ? 3.6 : 1.65}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}
