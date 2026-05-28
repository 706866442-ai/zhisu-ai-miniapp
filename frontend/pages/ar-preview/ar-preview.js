Page({
  data: {
    imagePath: '',
    makeupTitle: '清透自然妆',
    sceneText: '日常场景',
    makeupSummary: '完成一次妆造分析后，这里会展示最近一次 AI 妆造方案。',
    outfit: {
      title: '暂无衣橱穿搭方案',
      summary: '请先在穿搭模块上传全身照并生成衣橱搭配。',
      outfitFormula: '等待生成搭配公式',
      colorPalette: [],
      useOwnedLook: {},
      pieces: {},
      keywords: []
    },
    outfitPaletteText: '暂无推荐配色',
    outfitPieces: [],
    ownedItems: [],
    shoppingList: []
  },

  onShow() {
    this.loadLatest()
  },

  loadLatest() {
    const result = wx.getStorageSync('zhisu_result') || {}
    const faceImage = wx.getStorageSync('zhisu_image') || ''
    const outfit = wx.getStorageSync('zhisu_outfit_preview') || this.data.outfit
    const outfitImage = wx.getStorageSync('zhisu_outfit_fullbody_image') || ''
    this.setData({
      imagePath: outfitImage || faceImage || this.data.imagePath,
      makeupTitle: result.makeupStyle || this.data.makeupTitle,
      sceneText: result.scenarioName || outfit.sceneName || this.data.sceneText,
      makeupSummary: result.summary || this.data.makeupSummary,
      outfit,
      outfitPaletteText: outfit.colorPalette && outfit.colorPalette.length ? outfit.colorPalette.join(' / ') : '暂无推荐配色',
      outfitPieces: this.buildPieces(outfit.pieces || {}),
      ownedItems: outfit.useOwnedLook && outfit.useOwnedLook.items ? outfit.useOwnedLook.items : [],
      shoppingList: this.buildShopping(outfit.shoppingSuggestions || [])
    })
  },

  buildPieces(pieces) {
    const map = [
      { key: 'top', label: '上装' },
      { key: 'bottom', label: '下装' },
      { key: 'outerwear', label: '外套' },
      { key: 'shoes', label: '鞋子' },
      { key: 'bag', label: '包袋' }
    ]
    return map.map((item) => ({ label: item.label, value: pieces[item.key] || '暂无建议' }))
  },

  buildShopping(list) {
    return list.map(item => {
      if (typeof item === 'string') return { type: item, reason: '' }
      return { type: item.type || item.name || '建议补充单品', reason: item.reason || '' }
    })
  },

  choosePhoto() {
    wx.chooseImage({
      count: 1,
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        this.setData({ imagePath: res.tempFilePaths[0] })
      }
    })
  }
})
