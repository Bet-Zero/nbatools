import {isDefinition} from "../lib/definitionText"
import {useSuggestions} from "./explore/suggestions"
import { useState,forwardRef, type FormEvent, type KeyboardEvent } from "react";
import { Button, IconButton } from "../design-system";
import styles from "./QueryBar.module.css";

interface Props {
  ambiguity?:boolean;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (query: string) => void;
  onHistoryPrevious?: () => boolean;
  onHistoryNext?: () => boolean;
  disabled: boolean;
  busy?: boolean;
  label?: string;
  actionLabel?: string;
}

const QueryBar = forwardRef<HTMLTextAreaElement, Props>(function QueryBar(
  {
    ambiguity=false,value,
    onChange,
    onSubmit,
    onHistoryPrevious,
    onHistoryNext,
    disabled,
    busy = false,
    label = "Ask an NBA question",
    actionLabel = "Query",
  },
  ref,
) {
  const [cursor,move]=useState(0),[show,open]=useState(false),[active,highlight]=useState(-1)
  const [dismissed,dismiss]=useState("")
  const definition=isDefinition(value)
  const choices=useSuggestions(value,cursor,(show||ambiguity&&dismissed!==value)&&!busy&&!definition,ambiguity)
  function choose(index:number,fill=false){
   const choice=choices[index]
   if(!choice)return
   open(false);highlight(-1);onChange(choice.text)
   if(choice.caret==null&&!fill){onSubmit(choice.text);return}
   requestAnimationFrame(()=>{
    const input=document.querySelector<HTMLTextAreaElement>("#nba-query-input")
    input?.focus()
    const caret=choice.caret??choice.text.length
    input?.setSelectionRange(caret,caret)
    open(false)
   })
  }
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    open(false);highlight(-1);const q = value.trim();
    if (q && !busy && !disabled) onSubmit(q);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.nativeEvent.isComposing) return;
    if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;

    if(choices.length){
     if(e.key==="Escape"){e.preventDefault();dismiss(value);open(false);highlight(-1);return}
     if(e.key==="ArrowUp"||e.key==="ArrowDown"){e.preventDefault();highlight(e.key==="ArrowDown"?(active+1)%choices.length:active<=0?choices.length-1:active-1);return}
     if(e.key==="Enter"&&choices[active]){e.preventDefault();choose(active);return}
    }
    if (e.key === "Enter") {
      e.preventDefault();
      e.currentTarget.form?.requestSubmit();
      return;
    }
    if (e.key === "Escape" && value) {
      e.preventDefault();
      open(false);dismiss(value);
      return;
    }

    if (e.currentTarget.selectionStart !== e.currentTarget.selectionEnd) {
      return;
    }

    if (e.key === "ArrowUp" && onHistoryPrevious?.()) {
      e.preventDefault();
      return;
    }

    if (e.key === "ArrowDown" && onHistoryNext?.()) {
      e.preventDefault();
    }
  }

  return (
    <form className={styles.queryBar} onSubmit={handleSubmit} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))open(false)}}>
      <div className={styles.queryIntro}>
        {definition&&<p>Editable definition · Keep field names, order and grouping. Shift + Enter adds a line.</p>}
        <label className={styles.label} htmlFor="nba-query-input">
          {label}
        </label>
      </div>
      <div className={styles.inputWrapper}>
        <textarea
          id="nba-query-input"
          ref={ref}
          rows={definition?10:1}
          value={value}
          role="combobox" aria-autocomplete="list" aria-controls="suggested" aria-expanded={!!choices.length} aria-activedescendant={choices[active]?"choice-"+active:undefined}
          onFocus={e=>{move(e.target.selectionStart);open(true)}} onSelect={e=>move(e.currentTarget.selectionStart)}
          onCompositionStart={()=>open(false)}
          onCompositionEnd={()=>open(true)}
          onChange={(e) => {dismiss("");move(e.target.selectionStart);highlight(-1);open(!(e.nativeEvent as InputEvent).isComposing);onChange(e.target.value)}}
          onKeyDown={handleKeyDown}
          placeholder="Ask about players or teams"
          autoComplete="off"
          disabled={disabled}
        />
        {value && !disabled && (
          <IconButton
            type="button"
            className={styles.clearButton}
            onClick={() => onChange("")}
            aria-label="Clear query"
            icon="✕"
            size="sm"
            variant="ghost"
          />
        )}
      </div>
      <Button
        type="submit"
        className={styles.submitButton}
        disabled={disabled || !value.trim()}
        loading={busy}
        variant="primary"
        size="md"
      >
        {disabled ? "Running…" : busy ? "Searching…" : actionLabel}
      </Button>
      {!!choices.length&&<div className={styles.suggestions} id="suggested" role="listbox" aria-label={ambiguity?"Choose a player":"Suggestions"}>
      {choices.map((c,i)=><div key={c.label} role="option" aria-selected={active===i} id={"choice-"+i}><button type="button" onClick={()=>choose(i)}><small>{c.kind}</small> {c.label}</button>{c.kind==="Question"&&<button type="button" aria-label={"Fill "+c.text} onClick={()=>choose(i,true)}>Fill</button>}</div>)}</div>}
    </form>
  );
});

export default QueryBar;
