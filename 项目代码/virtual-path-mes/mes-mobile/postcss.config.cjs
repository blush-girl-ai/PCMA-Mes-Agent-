module.exports = {
  plugins: {
    // 移动端 viewport 适配：以 375 设计稿把 px 转 vw（Vant 与业务样式统一口径）
    'postcss-px-to-viewport-8-plugin': {
      unitToConvert: 'px',
      viewportWidth: 375,
      unitPrecision: 5,
      propList: ['*'],
      viewportUnit: 'vw',
      fontViewportUnit: 'vw',
      selectorBlackList: ['.ignore-vw'],
      minPixelValue: 2,
      mediaQuery: false,
      exclude: [],
    },
  },
}
