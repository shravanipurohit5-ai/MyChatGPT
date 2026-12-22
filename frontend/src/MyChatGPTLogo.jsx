function MyChatGPTLogo({ size = 45, className = "" }) {
  return (
    <img
      src="/logo.png"
      alt="MyChatGPT Logo"
      width={size}
      height={size}
      className={className}
      style={{
        width: size,
        height: size,
        objectFit: "contain",
        display: "block",
      }}
    />
  );
}

export default MyChatGPTLogo;
