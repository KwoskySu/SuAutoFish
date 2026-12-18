/** Read once at launch from this installation's SuAutoFish preference. */
export function autoUpdatesPaused():boolean {
  return typeof window!=='undefined' && (window as Window & {__SUAF_PAUSE_UPDATES__?:boolean}).__SUAF_PAUSE_UPDATES__===true;
}
export function allowUpdateAction(manual:boolean):boolean {
  return manual || !autoUpdatesPaused();
}
