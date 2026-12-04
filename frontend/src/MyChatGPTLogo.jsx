
function MyChatGPTLogo({ size = 45, className = "" }) {
  return (
    <img
      src="/logo.png"
      alt="S ChatGPT Logo"
      width={size}
      height={size}
      className={className}
      style={{
        width: size,
        height: size,
        objectFit: "contain",
        display: "block",
        flexShrink: 0
      }}
    />
  );
}

export default MyChatGPTLogo;

