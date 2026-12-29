import React from "react";

export default function City() {
  const repeat = (n, fn) => Array.from({ length: n }, (_, i) => fn(i));
  return (
    <svg aria-hidden="true" viewBox="0 0 460 180" className="city">
      <defs>
        <pattern id="shade" width="4" height="4" patternUnits="userSpaceOnUse">
          <path d="M0 4L4 0" stroke="#83988b" strokeWidth=".6" />
        </pattern>
        <g id="tree">
          <path d="M0 0v-40M0-14l-9-9M0-22l8-8" />
          <path fill="url(#shade)" d="M0-6C-30-6-6-56 0-56S30-6 0-6Z" />
        </g>
        <g id="wing" fill="#f8f7ef">
          <rect width="104" height="48" />
          <path d="M-4 2H108V7H-4ZM0 10H104M0 41H104" />
          {repeat(8, (i) => (
            <path
              key={i}
              fill="url(#shade)"
              d={`M${i * 13 + 3} 38v-24h7v24Z`}
            />
          ))}
        </g>
      </defs>
      <circle cx="322" cy="83" r="67" fill="#efb557" />
      <g stroke="#597867" strokeWidth="1.15" fill="none">
        {repeat(8, (i) => (
          <path
            key={i}
            opacity=".5"
            d={`M${58 - i * 7} ${124 + i * 5}Q137 ${65 + i * 4} 217 128T455 ${86 + i * 6}`}
          />
        ))}
        <path d="M102 54q6-2 10 4q2-6 9-7M136 37q5-1 8 4q2-6 8-6M384 27q7-1 10 4q3-6 8-6" />
        <use href="#wing" x="117" y="108" />
        <use href="#wing" x="289" y="108" />
        <g fill="#f8f7ef">
          <path d="M217 95Q217 60 255 48Q293 60 293 95Z" />
          {repeat(7, (i) => (
            <path key={i} d={`M255 48Q${211 + i * 15} 67 ${222 + i * 11} 95`} />
          ))}
          <path d="M255 48V20l18 4-18 5M248 50V42H262V50ZM211 92H299V97H211ZM216 97H294V112H216Z" />
          <path d="M198 112L255 91L312 112ZM198 112H312V117H198Z" />
          <path fill="url(#shade)" d="M205 117H305V154H205Z" />
          {repeat(8, (i) => (
            <rect key={i} x={203 + i * 14} y="117" width="6" height="37" />
          ))}
          <path d="M198 154H312V158H198ZM192 158H318V162H192Z" />
        </g>
        {[87, 105, 143, 369, 391, 411].map((x, i) => (
          <use
            key={x}
            href="#tree"
            transform={`translate(${x} 161) scale(${1 + (i % 2) * 0.35})`}
          />
        ))}
        <path d="M40 162H447M93 167H392M139 172H322" />
      </g>
    </svg>
  );
}
