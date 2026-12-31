import type { ToolIconName } from '../utils/toolPresentation'

interface ToolIconProps {
  name: ToolIconName
  class_name?: string
}

/**
 * 渲染工具语义对应的统一线性图标。
 *
 * Args:
 *   name: 工具语义图标名称。
 *   class_name: 可选额外样式类。
 */
export function ToolIcon({ name, class_name }: ToolIconProps) {
  const common = {
    'aria-hidden': true,
    focusable: 'false' as const,
    viewBox: '0 0 16 16',
    width: 16,
    height: 16,
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    className: class_name,
  }
  if (name === 'read') {
    return (
      <svg {...common}>
        <path d="M1.7 8s2.2-3.6 6.3-3.6S14.3 8 14.3 8s-2.2 3.6-6.3 3.6S1.7 8 1.7 8Z" />
        <circle cx="8" cy="8" r="1.55" />
      </svg>
    )
  }
  if (name === 'search') {
    return (
      <svg {...common}>
        <circle cx="7" cy="7" r="4.1" />
        <path d="m10.2 10.2 3.1 3.1" />
      </svg>
    )
  }
  if (name === 'folder') {
    return (
      <svg {...common}>
        <path d="M2.2 4.2h4l1.2 1.4h6.4v6.5a1 1 0 0 1-1 1H3.2a1 1 0 0 1-1-1V4.2Z" />
      </svg>
    )
  }
  if (name === 'terminal') {
    return (
      <svg {...common}>
        <rect x="2" y="2.6" width="12" height="10.8" rx="1.6" />
        <path d="m4.6 6 1.7 1.7L4.6 9.4M8.2 9.8h3" />
      </svg>
    )
  }
  if (name === 'pencil') {
    return (
      <svg {...common}>
        <path d="m10.9 2.9 2.2 2.2-7.7 7.7-3 .8.8-3 7.7-7.7Z" />
        <path d="m9.8 4 2.2 2.2" />
      </svg>
    )
  }
  if (name === 'globe') {
    return (
      <svg {...common}>
        <circle cx="8" cy="8" r="5.7" />
        <path d="M2.5 8h11M8 2.3c1.7 1.5 2.5 3.4 2.5 5.7S9.7 12.2 8 13.7C6.3 12.2 5.5 10.3 5.5 8S6.3 3.8 8 2.3Z" />
      </svg>
    )
  }
  if (name === 'plug') {
    return (
      <svg {...common}>
        <path d="M5.3 2.5v3M10.7 2.5v3M3.9 5.5h8.2v2.1a4.1 4.1 0 0 1-8.2 0V5.5ZM8 11.7v2" />
      </svg>
    )
  }
  if (name === 'bot') {
    return (
      <svg {...common}>
        <rect x="2.7" y="4.1" width="10.6" height="8.2" rx="2" />
        <path d="M8 2.2v1.9M5.6 8h.1M10.3 8h.1M5.5 10.2c1.6 1 3.4 1 5 0M1.7 8v2M14.3 8v2" />
      </svg>
    )
  }
  if (name === 'list') {
    return (
      <svg {...common}>
        <path d="M5.4 4.2h8M5.4 8h8M5.4 11.8h8" />
        <path d="M2.4 4.2h.2M2.4 8h.2M2.4 11.8h.2" />
      </svg>
    )
  }
  if (name === 'book') {
    return (
      <svg {...common}>
        <path d="M2.7 3.1h3.7A1.7 1.7 0 0 1 8 4.8v8.3a1.7 1.7 0 0 0-1.6-1.4H2.7V3.1ZM13.3 3.1H9.6A1.7 1.7 0 0 0 8 4.8v8.3a1.7 1.7 0 0 1 1.6-1.4h3.7V3.1Z" />
      </svg>
    )
  }
  if (name === 'chart') {
    return (
      <svg {...common}>
        <path d="M2.5 13.2h11M4.3 11V8.3M8 11V5.2M11.7 11V3.4" />
      </svg>
    )
  }
  if (name === 'file') {
    return (
      <svg {...common}>
        <path d="M4 2.3h5l3 3v8.4H4V2.3Z" />
        <path d="M9 2.5v3h3M5.8 8h4.4M5.8 10.3h4.4" />
      </svg>
    )
  }
  return (
    <svg {...common}>
      <path d="M9.6 2.6a3.4 3.4 0 0 0-3 5.2L2.7 11.7l1.6 1.6 3.9-3.9a3.4 3.4 0 0 0 5.2-3l-1.9 1.9-1.8-1.8 1.9-1.9a3.5 3.5 0 0 0-2 -2Z" />
    </svg>
  )
}