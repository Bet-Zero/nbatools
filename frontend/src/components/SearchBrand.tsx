// The seams are cut out of the ball so the mark follows each theme.
export default function SearchBrand() {
  return (
    <>
      <svg
        aria-hidden="true"
        viewBox="0 0 40 40"
        width="1.2em"
        height="1.2em"
        fill="currentColor"
      >
        <path d="M22.5 24.8 35.7 38a1.65 1.65 0 0 0 2.3-2.3L24.8 22.5Z" />
        <circle cx="15.6" cy="15.6" r="13.8" />
        <g fill="none" stroke="var(--bg-page)" strokeWidth="1.1">
          <path d="M4.4 6.4Q14 17 26.8 24.6M4.3 24.6Q14 15 29.4 13.1M13.1 1.6Q17 15 16.8 29.7M7.7 3.7Q13 9 11.4 14M20 2Q17 11 29 10M20 19Q20 25 25 26" />
        </g>
        <path
          d="M28 3v9m-4.5-4.5h9"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>
      <span>
        NBA <span>Tools</span>
      </span>
    </>
  );
}
