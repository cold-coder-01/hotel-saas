// Small inline outline icons (24×24, currentColor). Decorative: pair them with text or aria-labels.
type IconProps = { className?: string };

function Icon({ className = "h-5 w-5", d }: IconProps & { d: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <path d={d} />
    </svg>
  );
}

export const DashboardIcon = (p: IconProps) => (
  <Icon {...p} d="M4 5h6v6H4zM14 5h6v3h-6zM4 15h6v4H4zM14 12h6v7h-6z" />
);
export const RoomsIcon = (p: IconProps) => (
  <Icon {...p} d="M3 6v13M3 15h18m0 4v-7a3 3 0 0 0-3-3h-8v6M7 12.5a1.75 1.75 0 1 0 0-3.5 1.75 1.75 0 0 0 0 3.5z" />
);
export const MenuIcon = (p: IconProps) => <Icon {...p} d="M4 6h16M4 12h16M4 18h16" />;
export const CloseIcon = (p: IconProps) => <Icon {...p} d="M6 6l12 12M18 6 6 18" />;
export const SignOutIcon = (p: IconProps) => (
  <Icon {...p} d="M15 12H4m0 0 4-4m-4 4 4 4m5-11h5a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-5" />
);
export const InspectedIcon = (p: IconProps) => (
  <Icon {...p} d="m9 12 2 2 4-4m-3-7a12 12 0 0 1-8.5 3.5Q3 8 3 9.5C3 15 6.8 19.7 12 21c5.2-1.3 9-6 9-11.5q0-1.5-.5-3A12 12 0 0 1 12 3z" />
);
export const CleanIcon = (p: IconProps) => (
  <Icon {...p} d="M5 3v4M3 5h4m-1 11v4m-2-2h4m5-15 2.3 6.9L22 12l-6.7 2.1L13 21l-2.3-6.9L4 12l6.7-2.1z" />
);
export const DirtyIcon = (p: IconProps) => <Icon {...p} d="M12 3c3 4 6 7.2 6 10.5a6 6 0 0 1-12 0C6 10.2 9 7 12 3z" />;
export const OutOfOrderIcon = (p: IconProps) => (
  <Icon {...p} d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z" />
);
export const FrontDeskIcon = (p: IconProps) => (
  <Icon {...p} d="M4 17h16M6 17a6 6 0 0 1 12 0M12 8V6m-2 0h4M3 20h18" />
);
export const ReservationsIcon = (p: IconProps) => (
  <Icon {...p} d="M7 3v3m10-3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm3 7h3m-3 4h6" />
);
export const TapeChartIcon = (p: IconProps) => (
  <Icon {...p} d="M4 5v14m0-11h7m-7 5h12m-7 5h9M4 19h16" />
);
export const FoliosIcon = (p: IconProps) => (
  <Icon {...p} d="M6 3h9l3 3v15H6zM9 9h6M9 13h6M9 17h3" />
);
export const PlusIcon = (p: IconProps) => <Icon {...p} d="M12 5v14M5 12h14" />;
export const ChevronLeftIcon = (p: IconProps) => <Icon {...p} d="m15 6-6 6 6 6" />;
export const ChevronRightIcon = (p: IconProps) => <Icon {...p} d="m9 6 6 6-6 6" />;
