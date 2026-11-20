declare module '@wangeditor/editor-for-vue' {
  import type { DefineComponent, PropType } from 'vue'
  import type { IEditorConfig, IToolbarConfig, IDomEditor, SlateDescendant } from '@wangeditor/editor'

  export const Editor: DefineComponent<{
    mode?: string
    defaultContent?: SlateDescendant[]
    defaultHtml?: string
    defaultConfig?: Partial<IEditorConfig>
    modelValue?: string
  }, object, unknown>

  export const Toolbar: DefineComponent<{
    editor?: IDomEditor
    mode?: string
    defaultConfig?: Partial<IToolbarConfig>
  }, object, unknown>
}
