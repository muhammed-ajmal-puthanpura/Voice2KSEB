import type { LucideIcon } from 'lucide-react';
import {
  ZapOff, Flame, Activity, Cpu, Lightbulb, Gauge, Receipt, PlugZap, Cable, Sun, Zap,
} from 'lucide-react';

const MAP: Record<string, LucideIcon> = {
  'zap-off': ZapOff,
  'flame': Flame,
  'activity': Activity,
  'cpu': Cpu,
  'lamp': Lightbulb,
  'gauge': Gauge,
  'receipt': Receipt,
  'plug-zap': PlugZap,
  'cable': Cable,
  'sun': Sun,
};

export function CategoryIcon({ id, icon, size = 20, color, strokeWidth = 2, className }: {
  id?: string;
  icon?: string;
  size?: number;
  color?: string;
  strokeWidth?: number;
  className?: string;
}) {
  const key = icon || (id === 'safety' ? 'flame' : 'zap-off');
  const Icon = MAP[key] || Zap;
  return <Icon size={size} color={color} strokeWidth={strokeWidth} className={className} />;
}
