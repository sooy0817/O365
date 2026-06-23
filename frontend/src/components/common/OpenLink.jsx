export default function OpenLink({ href, children = "열기" }) {
  if (!href) return null;

  return (
    <a href={href} target="_blank" rel="noreferrer" className="openLink">
      {children}
    </a>
  );
}

