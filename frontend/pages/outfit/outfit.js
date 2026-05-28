const app = getApp()

Page({
  data: {
    fullBodyImage: '',
    isScanning: false,
    isLoading: false,
    errorMessage: '',
    scanDone: false,
    scanInfo: {},
    poseInfo: {},
    colorText: '',

    currentTop: '',
    currentBottom: '',
    currentOuterwear: '',
    currentShoes: '',
    currentBag: '',
    bodyNotes: '',
    customCloset: '',
    currentProfile: 'campus',
    currentProfileName: '校园成长',
    wardrobeMemoryKey: 'zhisu_wardrobe_memory_v1',
    wardrobeMemoryLoaded: false,
    wardrobeMemoryCount: 0,
    wardrobeMemoryUpdatedAt: '',
    newItemCategory: 'tops',
    newItemName: '',
    categoryOptions: [
      { value: 'tops', name: '上装' },
      { value: 'bottoms', name: '下装' },
      { value: 'outerwears', name: '外套' },
      { value: 'shoes', name: '鞋子' },
      { value: 'bags', name: '包袋' },
      { value: 'accessories', name: '配饰' }
    ],

    selectedScene: 'campus',
    selectedSeason: 'spring',
    selectedStyle: 'clean',
    selectedColor: 'free',
    selectedPriority: 'comfort',

    resultReady: false,
    outfitResult: {},
    piecesList: [],
    colorPaletteText: '',
    shoppingList: [],
    ownedItems: [],
    tweakKeep: [],
    tweakChange: [],

    sceneOptions: [
      { value: 'campus', name: '校园日常', desc: '上课、社团、图书馆，干净舒适优先' },
      { value: 'commute', name: '通勤上课', desc: '利落清爽，兼顾精神感与行动方便' },
      { value: 'date', name: '轻约会', desc: '亲和柔和，有氛围但不过度用力' },
      { value: 'interview', name: '面试/证件照', desc: '稳重得体，突出可靠和整洁' },
      { value: 'party', name: '朋友聚会', desc: '保留亮点，适合拍照和社交' },
      { value: 'travel', name: '周末出行', desc: '耐走舒适，也有出片记忆点' }
    ],
    seasonOptions: [
      { value: 'spring', name: '春秋微凉' },
      { value: 'summer', name: '夏季清爽' },
      { value: 'autumn', name: '秋季层次' },
      { value: 'winter', name: '冬季保暖' }
    ],
    styleOptions: [
      { value: 'clean', name: '干净简约' },
      { value: 'sweet', name: '元气甜美' },
      { value: 'soft', name: '温柔氛围' },
      { value: 'casual', name: '休闲松弛' },
      { value: 'pro', name: '利落通勤' },
      { value: 'minimal', name: '高级极简' }
    ],
    colorOptions: [
      { value: 'free', name: '无特别偏好' },
      { value: 'neutral', name: '黑白灰' },
      { value: 'warm', name: '奶茶暖色' },
      { value: 'cool', name: '蓝灰冷调' },
      { value: 'bright', name: '明亮低饱和' }
    ],
    priorityOptions: [
      { value: 'comfort', name: '舒适好走' },
      { value: 'photogenic', name: '上镜出片' },
      { value: 'formal', name: '得体稳重' },
      { value: 'budget', name: '用已有衣服' },
      { value: 'quick', name: '快速出门' }
    ],
    wardrobeGroups: [
      {
        key: 'tops', title: '已有上装',
        options: ['白色衬衫', '黑色T恤', '浅色卫衣', '针织开衫', '短款上衣', '条纹上衣'].map(name => ({ name, selected: false }))
      },
      {
        key: 'bottoms', title: '已有下装',
        options: ['浅蓝牛仔裤', '深色直筒裤', '西装裤', '半身裙', '运动裤', '工装裤'].map(name => ({ name, selected: false }))
      },
      {
        key: 'outerwears', title: '外套/叠穿',
        options: ['西装外套', '牛仔外套', '风衣', '针织马甲', '薄开衫', '羽绒服'].map(name => ({ name, selected: false }))
      },
      {
        key: 'shoes', title: '鞋子',
        options: ['白色运动鞋', '帆布鞋', '乐福鞋', '短靴', '低跟鞋', '凉鞋'].map(name => ({ name, selected: false }))
      },
      {
        key: 'bags', title: '包袋',
        options: ['帆布包', '双肩包', '托特包', '腋下包', '斜挎包', '小手提包'].map(name => ({ name, selected: false }))
      },
      {
        key: 'accessories', title: '配饰',
        options: ['小耳饰', '手表', '发夹', '棒球帽', '细项链', '围巾'].map(name => ({ name, selected: false }))
      }
    ]
  },

  onLoad() {
    this.applyPreferredStyle()
  },

  onShow() {
    const profile = wx.getStorageSync(app.globalData.profileKey) || { value: 'campus', name: '校园成长' }
    this.setData({ currentProfile: profile.value || 'campus', currentProfileName: profile.name || '校园成长' })
    this.loadWardrobeMemory(false)
    const latest = wx.getStorageSync('zhisu_outfit_preview')
    const image = wx.getStorageSync('zhisu_outfit_fullbody_image')
    if (image && !this.data.fullBodyImage) this.setData({ fullBodyImage: image })
    if (latest && latest.title && !this.data.resultReady) this.renderResult(latest, false)
  },

  applyPreferredStyle() {
    const userId = wx.getStorageSync(app.globalData.userIdKey)
    if (!userId) return
    wx.request({
      url: app.globalData.apiBaseUrl + '/api/growth-report',
      data: { userId },
      timeout: 8000,
      success: (res) => {
        if (!res.data || !res.data.success) return
        const top = (res.data.topStyles || [])[0]
        if (!top) return
        const topStyle = top[0]
        const matched = this.data.styleOptions.find(item => item.value === topStyle || item.name === topStyle)
        if (matched) this.setData({ selectedStyle: matched.value })
      },
      fail: () => {}
    })
  },

  chooseFullBodyPhoto() {
    wx.chooseImage({
      count: 1,
      sizeType: ['compressed'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const path = res.tempFilePaths[0]
        wx.setStorageSync('zhisu_outfit_fullbody_image', path)
        this.setData({
          fullBodyImage: path,
          scanDone: false,
          scanInfo: {},
    poseInfo: {},
          colorText: '',
          errorMessage: '',
          resultReady: false
        })
      }
    })
  },

  scanPhoto() {
    if (!this.data.fullBodyImage) {
      wx.showToast({ title: '请先上传全身照', icon: 'none' })
      return
    }
    if (this.data.isScanning) return
    this.setData({ isScanning: true, errorMessage: '' })
    wx.showLoading({ title: '读取穿着中' })
    wx.uploadFile({
      url: app.globalData.apiBaseUrl + '/api/scan-outfit-photo',
      filePath: this.data.fullBodyImage,
      name: 'file',
      timeout: 60000,
      success: (res) => {
        let data = {}
        try { data = JSON.parse(res.data) } catch (e) {}
        if (res.statusCode >= 200 && res.statusCode < 300 && data.success) {
          const scan = data.scan || {}
          const colors = scan.colorSummary || data.localColors || []
          this.setData({
            scanDone: true,
            scanInfo: scan,
            poseInfo: data.pose || {},
            colorText: colors.length ? colors.join(' / ') : '请根据实物颜色确认',
            currentTop: this.cleanScanValue(scan.currentTop, this.data.currentTop),
            currentBottom: this.cleanScanValue(scan.currentBottom, this.data.currentBottom),
            currentOuterwear: this.cleanScanValue(scan.currentOuterwear, this.data.currentOuterwear),
            currentShoes: this.cleanScanValue(scan.currentShoes, this.data.currentShoes),
            currentBag: this.cleanScanValue(scan.currentBag, this.data.currentBag),
            bodyNotes: scan.bodyNotes || this.data.bodyNotes || '请确认是否全身入镜、光线清晰。'
          })
          wx.showToast({ title: '请确认穿着', icon: 'success' })
        } else {
          this.setData({ errorMessage: '图片暂时没有读取成功，请换一张全身清晰照片再试。' })
        }
      },
      fail: (err) => {
        console.error('scan outfit failed', err)
        this.setData({ errorMessage: '图片上传暂时失败，请确认后端已启动。' })
      },
      complete: () => {
        wx.hideLoading()
        this.setData({ isScanning: false })
      }
    })
  },

  cleanScanValue(value, fallback) {
    if (!value) return fallback || ''
    const text = String(value)
    if (text.indexOf('需要用户确认') >= 0 || text.indexOf('请手动') >= 0) return fallback || ''
    return text
  },

  handleInput(e) {
    const field = e.currentTarget.dataset.field
    this.setData({ [field]: e.detail.value })
  },

  selectOption(e) {
    const type = e.currentTarget.dataset.type
    const value = e.currentTarget.dataset.value
    const map = { scene: 'selectedScene', season: 'selectedSeason', style: 'selectedStyle', color: 'selectedColor', priority: 'selectedPriority' }
    if (map[type]) this.setData({ [map[type]]: value })
  },

  toggleWardrobe(e) {
    const groupIndex = Number(e.currentTarget.dataset.group)
    const optionIndex = Number(e.currentTarget.dataset.index)
    const groups = this.data.wardrobeGroups.slice()
    groups[groupIndex].options[optionIndex].selected = !groups[groupIndex].options[optionIndex].selected
    this.setData({ wardrobeGroups: groups })
    this.updateWardrobeStats(groups, this.data.wardrobeMemoryUpdatedAt)
  },


  buildWardrobeMemory() {
    const groups = this.data.wardrobeGroups.map(group => ({
      key: group.key,
      title: group.title,
      options: group.options.map(item => ({
        name: item.name,
        selected: !!item.selected,
        custom: !!item.custom
      }))
    }))
    const selectedCount = groups.reduce((sum, group) => sum + group.options.filter(item => item.selected).length, 0)
    return {
      version: 1,
      updatedAt: this.formatTime(new Date()),
      profile: this.data.currentProfile,
      groups,
      customCloset: this.data.customCloset || '',
      selectedCount
    }
  },

  updateWardrobeStats(groups, updatedAt) {
    const source = groups || this.data.wardrobeGroups
    const count = source.reduce((sum, group) => sum + group.options.filter(item => item.selected).length, 0)
    this.setData({ wardrobeMemoryCount: count, wardrobeMemoryUpdatedAt: updatedAt || this.data.wardrobeMemoryUpdatedAt || '' })
  },

  mergeWardrobeGroups(savedGroups) {
    const current = this.data.wardrobeGroups.map(group => ({
      ...group,
      options: group.options.map(item => ({ ...item }))
    }))
    if (!Array.isArray(savedGroups)) return current
    savedGroups.forEach(savedGroup => {
      const target = current.find(group => group.key === savedGroup.key)
      if (!target || !Array.isArray(savedGroup.options)) return
      savedGroup.options.forEach(savedItem => {
        const name = String(savedItem.name || '').trim()
        if (!name) return
        const existing = target.options.find(item => item.name === name)
        if (existing) {
          existing.selected = !!savedItem.selected
          existing.custom = !!savedItem.custom
        } else {
          target.options.push({ name, selected: !!savedItem.selected, custom: true })
        }
      })
    })
    return current
  },

  loadWardrobeMemory(showToast = true) {
    const memory = wx.getStorageSync(this.data.wardrobeMemoryKey)
    if (!memory || !memory.groups) {
      this.updateWardrobeStats(this.data.wardrobeGroups, '')
      if (showToast) wx.showToast({ title: '暂无衣橱记忆', icon: 'none' })
      return
    }
    const groups = this.mergeWardrobeGroups(memory.groups)
    this.setData({
      wardrobeGroups: groups,
      customCloset: memory.customCloset || this.data.customCloset || '',
      wardrobeMemoryLoaded: true,
      wardrobeMemoryUpdatedAt: memory.updatedAt || ''
    })
    this.updateWardrobeStats(groups, memory.updatedAt || '')
    if (showToast) wx.showToast({ title: '已载入衣橱记忆', icon: 'success' })
  },

  saveWardrobeMemory(showToast = true) {
    const memory = this.buildWardrobeMemory()
    wx.setStorageSync(this.data.wardrobeMemoryKey, memory)
    this.setData({
      wardrobeMemoryLoaded: true,
      wardrobeMemoryUpdatedAt: memory.updatedAt,
      wardrobeMemoryCount: memory.selectedCount
    })
    this.syncWardrobeMemoryToServer(memory)
    if (showToast) wx.showToast({ title: '衣橱已记住', icon: 'success' })
  },

  syncWardrobeMemoryToServer(memory) {
    const userId = wx.getStorageSync(app.globalData.userIdKey) || 'anonymous'
    wx.request({
      url: app.globalData.apiBaseUrl + '/api/wardrobe-memory',
      method: 'POST',
      timeout: 8000,
      header: { 'content-type': 'application/json' },
      data: { userId, memory },
      fail: () => {
        // 服务端记忆失败不影响本地衣橱记忆。
      }
    })
  },

  addWardrobeItem() {
    const name = String(this.data.newItemName || '').trim()
    if (!name) {
      wx.showToast({ title: '请输入单品名称', icon: 'none' })
      return
    }
    const category = this.data.newItemCategory || 'tops'
    const groups = this.data.wardrobeGroups.map(group => ({
      ...group,
      options: group.options.map(item => ({ ...item }))
    }))
    const target = groups.find(group => group.key === category)
    if (!target) return
    const existing = target.options.find(item => item.name === name)
    if (existing) {
      existing.selected = true
      wx.showToast({ title: '已勾选该单品', icon: 'success' })
    } else {
      target.options.push({ name, selected: true, custom: true })
      wx.showToast({ title: '已加入衣橱', icon: 'success' })
    }
    this.setData({ wardrobeGroups: groups, newItemName: '' })
    this.updateWardrobeStats(groups, this.data.wardrobeMemoryUpdatedAt)
    this.saveWardrobeMemory(false)
  },

  selectNewItemCategory(e) {
    const value = e.currentTarget.dataset.value
    this.setData({ newItemCategory: value })
  },

  clearWardrobeMemory() {
    wx.showModal({
      title: '清空衣橱记忆？',
      content: '只会清空已记住的衣橱单品和勾选状态，不影响历史穿搭结果。',
      confirmText: '清空',
      confirmColor: '#d92d20',
      success: (res) => {
        if (!res.confirm) return
        wx.removeStorageSync(this.data.wardrobeMemoryKey)
        const groups = this.data.wardrobeGroups.map(group => ({
          ...group,
          options: group.options.filter(item => !item.custom).map(item => ({ ...item, selected: false }))
        }))
        this.setData({ wardrobeGroups: groups, customCloset: '', wardrobeMemoryLoaded: false, wardrobeMemoryUpdatedAt: '', wardrobeMemoryCount: 0 })
        wx.showToast({ title: '已清空', icon: 'success' })
      }
    })
  },

  getSelectedWardrobe() {
    const selected = {}
    this.data.wardrobeGroups.forEach(group => {
      selected[group.key] = group.options.filter(item => item.selected).map(item => item.name)
    })
    return selected
  },

  generateWardrobeOutfit() {
    if (this.data.isLoading) return
    const selected = this.getSelectedWardrobe()
    const hasCloset = Object.keys(selected).some(key => selected[key] && selected[key].length)
    if (!hasCloset && !this.data.customCloset.trim()) {
      wx.showToast({ title: '请至少选择一些已有衣服', icon: 'none' })
      return
    }
    this.setData({ isLoading: true, errorMessage: '' })
    wx.showLoading({ title: '搭配生成中' })
    wx.request({
      url: app.globalData.apiBaseUrl + '/api/generate-wardrobe-outfit',
      method: 'POST',
      timeout: 70000,
      header: { 'content-type': 'application/x-www-form-urlencoded' },
      data: {
        profile: this.data.currentProfile,
        scene: this.data.selectedScene,
        season: this.data.selectedSeason,
        style: this.data.selectedStyle,
        color: this.data.selectedColor,
        priority: this.data.selectedPriority,
        currentTop: this.data.currentTop,
        currentBottom: this.data.currentBottom,
        currentOuterwear: this.data.currentOuterwear,
        currentShoes: this.data.currentShoes,
        currentBag: this.data.currentBag,
        bodyNotes: this.data.bodyNotes,
        localColors: this.data.colorText,
        closetTops: JSON.stringify(selected.tops || []),
        closetBottoms: JSON.stringify(selected.bottoms || []),
        closetOuterwears: JSON.stringify(selected.outerwears || []),
        closetShoes: JSON.stringify(selected.shoes || []),
        closetBags: JSON.stringify(selected.bags || []),
        closetAccessories: JSON.stringify(selected.accessories || []),
        customCloset: this.data.customCloset
      },
      success: (res) => {
        if (res.statusCode >= 200 && res.statusCode < 300 && res.data && res.data.success) {
          const result = this.buildResult(res.data)
          this.renderResult(result, true)
          this.saveToHistory(result)
          this.saveWardrobeMemory(false)
          wx.showToast({ title: '方案已生成', icon: 'success' })
        } else {
          this.setData({ errorMessage: '穿搭方案暂时没有生成成功，请稍后再试。' })
        }
      },
      fail: (err) => {
        console.error('generate wardrobe outfit failed', err)
        this.setData({ errorMessage: '穿搭方案暂时没有生成成功，请确认后端已启动。' })
      },
      complete: () => {
        wx.hideLoading()
        this.setData({ isLoading: false })
      }
    })
  },

  buildResult(data) {
    const raw = data.result || {}
    return {
      id: String(Date.now()) + '-' + Math.floor(Math.random() * 10000),
      createdAt: this.formatTime(new Date()),
      imagePath: this.data.fullBodyImage,
      source: raw.source || 'local-rule',
      llmUsed: raw.llmUsed ? true : false,
      profileName: this.data.currentProfileName,
      aiSourceLabel: raw.llmUsed ? '千问 AI 衣橱方案' : '基础规则方案',
      title: raw.title || '衣橱穿搭方案',
      summary: raw.summary || '已生成一套结合已有衣服的穿搭方案。',
      keywords: raw.keywords || [],
      sceneName: raw.sceneName || '',
      seasonName: raw.seasonName || '',
      styleName: raw.styleName || '',
      colorPreference: raw.colorPreference || '',
      priorityName: raw.priorityName || '',
      currentOutfitSummary: raw.currentOutfitSummary || '',
      outfitGoal: raw.outfitGoal || '',
      suitabilityReason: raw.suitabilityReason || '',
      outfitFormula: raw.outfitFormula || '',
      colorPalette: raw.colorPalette || [],
      useOwnedLook: raw.useOwnedLook || {},
      tweakCurrentLook: raw.tweakCurrentLook || {},
      pieces: raw.pieces || {},
      shoppingSuggestions: raw.shoppingSuggestions || [],
      avoidList: raw.avoidList || [],
      arPreviewPlan: raw.arPreviewPlan || '',
      careNote: raw.careNote || '穿搭建议仅供参考，可按个人喜好调整。'
    }
  },

  renderResult(result, shouldStore) {
    const piecesList = this.buildPiecesList(result.pieces || {})
    const shoppingList = (result.shoppingSuggestions || []).map(item => {
      if (typeof item === 'string') return { type: item, reason: '' }
      return { type: item.type || item.name || '建议补充单品', reason: item.reason || '' }
    })
    const owned = (result.useOwnedLook && result.useOwnedLook.items) || []
    const keep = (result.tweakCurrentLook && result.tweakCurrentLook.keep) || []
    const change = (result.tweakCurrentLook && result.tweakCurrentLook.change) || []
    this.setData({
      outfitResult: result,
      piecesList,
      shoppingList,
      ownedItems: owned,
      tweakKeep: keep,
      tweakChange: change,
      colorPaletteText: result.colorPalette && result.colorPalette.length ? result.colorPalette.join(' / ') : '按已有衣服灵活调整',
      resultReady: true,
      errorMessage: ''
    })
    if (shouldStore) {
      wx.setStorageSync('zhisu_outfit_preview', result)
      if (result.imagePath) wx.setStorageSync('zhisu_outfit_fullbody_image', result.imagePath)
    }
  },

  buildPiecesList(pieces) {
    const map = [
      { key: 'top', label: '上装' },
      { key: 'bottom', label: '下装' },
      { key: 'outerwear', label: '外套/叠穿' },
      { key: 'shoes', label: '鞋子' },
      { key: 'bag', label: '包袋' },
      { key: 'accessories', label: '配饰' }
    ]
    return map.map(item => ({ label: item.label, value: pieces[item.key] || '可按已有单品灵活选择。' }))
  },

  saveToHistory(result) {
    const key = 'zhisu_outfit_history'
    const oldList = wx.getStorageSync(key) || []
    wx.setStorageSync(key, [result].concat(oldList).slice(0, 20))
  },

  clearResult() {
    this.setData({ resultReady: false, outfitResult: {}, piecesList: [], shoppingList: [], ownedItems: [], tweakKeep: [], tweakChange: [] })
  },

  copyOutfit() {
    const r = this.data.outfitResult || {}
    const text = [
      '智塑衣橱穿搭方案',
      '标题：' + (r.title || ''),
      '目标：' + (r.outfitGoal || ''),
      '公式：' + (r.outfitFormula || ''),
      '已有衣服方案：' + ((r.useOwnedLook && r.useOwnedLook.items || []).join(' / ')),
      '建议补充：' + (this.data.shoppingList.map(x => x.type).join(' / ')),
      '提示：' + (r.careNote || '')
    ].filter(line => line.replace(/.*：/, '').trim()).join('\n')
    wx.setClipboardData({ data: text, success: () => wx.showToast({ title: '已复制方案', icon: 'success' }) })
  },

  goAr() {
    wx.switchTab({ url: '/pages/ar-preview/ar-preview' })
  },

  formatTime(date) {
    const pad = n => (n < 10 ? '0' + n : '' + n)
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
  }
})
