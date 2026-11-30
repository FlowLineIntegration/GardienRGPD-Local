/* Icônes : catégories de la taxonomie et types de documents (lucide, ISC) / taxonomy and document-kind icons. */

import {
  Baby,
  ClipboardList,
  ClipboardPaste,
  Dna,
  FileSpreadsheet,
  FileText,
  Fingerprint,
  Gavel,
  Globe,
  Heart,
  HeartPulse,
  House,
  Landmark,
  Mail,
  MapPin,
  Presentation,
  Puzzle,
  Sparkles,
  Tag as TagIcon,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { kindKey } from "../lib/format";

const CATEGORY_ICONS: Record<string, LucideIcon> = {
  "heart-pulse": HeartPulse,
  dna: Dna,
  fingerprint: Fingerprint,
  globe: Globe,
  landmark: Landmark,
  sparkles: Sparkles,
  users: Users,
  heart: Heart,
  gavel: Gavel,
  wallet: Wallet,
  home: House,
  baby: Baby,
  clipboard: ClipboardList,
  "map-pin": MapPin,
  puzzle: Puzzle,
};

export function CategoryIcon({ name, size = "1.05em" }: { name?: string; size?: string | number }) {
  const Icon = (name && CATEGORY_ICONS[name]) || TagIcon;
  return <Icon width={size} height={size} aria-hidden="true" strokeWidth={2} className="cat-icon" />;
}

export function DocKindIcon({ kind, source, size = 26 }: { kind: string; source?: string; size?: number }) {
  const key = source === "paste" ? "paste" : kindKey(kind);
  const Icon =
    key === "excel" || key === "csv"
      ? FileSpreadsheet
      : key === "powerpoint"
        ? Presentation
        : key === "email"
          ? Mail
          : key === "paste"
            ? ClipboardPaste
            : FileText;
  return <Icon width={size} height={size} aria-hidden="true" strokeWidth={1.7} className="kind-icon" />;
}
