"use strict";

(function (root) {
  const LABOR_HOURS_PER_PERSON = 2000;
  const FISHERIES = ["lake", "coastal", "river", "secondary_river", "floodplain", "estuary"];
  const defaultFishingLabor = {river: 0.90, secondary_river: 1, floodplain: 0.85, estuary: 0.70};

  function aquaticFlows(cell, catalog, technology, kinds = FISHERIES.slice(0, 3), withdrawals) {
    if (cell.surface_class_code !== 2) return [];
    const fishing = catalog.fishing ?? {edible_fraction: 0.78, processing_survival: 0.9, storage_survival: 0.64, labor_hours_per_kg_catch: 0.75};
    const processing = Math.min(1, fishing.processing_survival * technology.processing_survival_multiplier);
    const storage = Math.min(1, fishing.storage_survival * technology.storage_survival_multiplier);
    return kinds.flatMap(kind => {
      const entitlement = cell[`${kind}_fishing_entitlement_kg_per_year`];
      if (!Number.isFinite(entitlement) || entitlement <= 0) return [];
      const systemId = `${kind}_fishing`;
      const efficiency = technology.aquatic_yield_multiplier_by_system?.[systemId] ?? 1;
      const laborMultiplier = technology.aquatic_labor_multiplier_by_system?.[systemId] ?? 1;
      const laborCost = fishing[`${kind}_labor_hours_per_kg_catch`] ?? defaultFishingLabor[kind] ?? fishing.labor_hours_per_kg_catch;
      const grossOutput = (withdrawals?.[kind] ?? entitlement) * efficiency;
      const edibleBefore = grossOutput * fishing.edible_fraction;
      const afterProcessing = edibleBefore * processing;
      const edible = afterProcessing * storage;
      return [{systemId, name: `${kind.replaceAll("_", " ")} fishing`, domain: "Aquatic", landClass: null,
        foodId: "food.fish", allocation: efficiency, sourceArea: 0, allocatedArea: 0, grossInput: grossOutput,
        grossOutput, conversionLoss: 0, inedibleLoss: grossOutput - edibleBefore, processingLoss: edibleBefore - afterProcessing,
        storageLoss: afterProcessing - edible, edible, labor: grossOutput * laborCost * laborMultiplier,
        entitlement, unusedAquatic: entitlement - grossOutput}];
    });
  }

  function simplexMaximize(a,b,c,stable=false,epsilon=1e-10,priority) {
    const rows=a.length,variables=c.length,width=variables+rows+1,tableau=Array.from({length:rows+(priority?2:1)},()=>Array(width).fill(0)),basis=Array.from({length:rows},(_,i)=>variables+i);
    for(let row=0;row<rows;row++){for(let col=0;col<variables;col++)tableau[row][col]=a[row][col];tableau[row][variables+row]=1;tableau[row][width-1]=b[row];}
    c.forEach((value,col)=>tableau[rows][col]=-value);
    if (priority) priority.forEach((value, col) => { tableau[rows+1][col] = -value; });
    for(let iteration=0;iteration<10000;iteration++){
      // Maximize the priority objective first. Then improve population only
      // along directions that preserve the achieved managed allocation.
      const priorityRow = priority && tableau[rows+1];
      const optimizingPriority = priorityRow && priorityRow.slice(0,-1).some(value => value < -epsilon);
      const prices = optimizingPriority ? priorityRow : tableau[rows];
      const canEnter = column => optimizingPriority || !priorityRow || Math.abs(priorityRow[column]) <= epsilon;
      let entering=prices.slice(0,-1).findIndex((value,column)=>value < -epsilon && canEnter(column));
      if (stable && entering >= 0) {
        for (let column=entering+1;column<width-1;column++) {
          if (prices[column] < prices[entering] && canEnter(column)) entering=column;
        }
      }
      if(entering<0){const solution=Array(variables).fill(0);basis.forEach((basic,row)=>{if(basic<variables)solution[basic]=Math.max(0,tableau[row][width-1]);});return {value:tableau[rows][width-1],solution};}
      const candidates=[];for(let row=0;row<rows;row++)if(tableau[row][entering]>epsilon)candidates.push([(stable ? Math.max(0,tableau[row][width-1]) : tableau[row][width-1])/tableau[row][entering],basis[row],row]);
      if(!candidates.length)throw Error("Settlement allocation is unbounded");
      candidates.sort((left,right)=>left[0]-right[0]||left[1]-right[1]);
      let leaving=candidates[0][2];
      if (stable) {
        const limit=candidates[0][0]+1e-12;
        for (const [ratio,,row] of candidates) {
          if (ratio>limit) break;
          if (tableau[row][entering]>tableau[leaving][entering]) leaving=row;
        }
      }
      const pivot=tableau[leaving][entering];tableau[leaving]=tableau[leaving].map(value=>value/pivot);
      for(let row=0;row<tableau.length;row++){if(row===leaving)continue;const factor=tableau[row][entering];if(Math.abs(factor)>epsilon)tableau[row]=tableau[row].map((value,col)=>value-factor*tableau[leaving][col]);}basis[leaving]=entering;
    }
    throw Error("Settlement allocation did not converge");
  }

  function maximizeProduction(rows, limits, objective, priority) {
    for (const epsilon of [1e-9, 1e-8, 1e-10]) {
      let solution;
      try {
        ({solution} = simplexMaximize(rows, limits, objective, true, epsilon, priority));
      } catch {
        continue;
      }
      if (solution.every(Number.isFinite) && rows.every((row, i) =>
        row.reduce((total, coefficient, j) => total + coefficient * solution[j], 0) <= limits[i] + 1e-8)) {
        return solution;
      }
    }
    throw Error("Food production allocation could not find a numerically feasible plan.");
  }

  function settlementFoodNutrient(food,nutrient) {
    if(nutrient==="energy")return food.energy_kcal_per_edible_kg;
    if(nutrient==="protein")return food.protein_kg_per_edible_kg;
    if(nutrient==="fat")return food.fat_kg_per_edible_kg;
    if(nutrient==="fibre")return food.fibre_kg_per_edible_kg;
    return food.is_animal_derived?food.protein_kg_per_edible_kg:0;
  }

  function settlementRequirement(species,nutrient) {
    const values={energy:species.energy_requirement_kcal_per_day,protein:species.protein_requirement_g_per_day/1000,fat:species.fat_requirement_g_per_day/1000,fibre:species.fibre_requirement_g_per_day/1000,animal_derived_protein:species.animal_derived_protein_requirement_g_per_day/1000};return values[nutrient]*365;
  }

  function evaluateSettlementInBrowser(ledger,mix) {
    const speciesIds=Object.keys(mix).filter(id=>mix[id]>0).sort(),foodIds=Object.keys(ledger.supply).filter(id=>ledger.supply[id]>0).sort(),nutrients=["energy","protein","fat","fibre","animal_derived_protein"],variables=speciesIds.flatMap(speciesId=>foodIds.map(foodId=>[speciesId,foodId])),populationIndex=variables.length,count=populationIndex+1,a=[],b=[];
    const laborCapacityPerPerson=ledger.catalog.reference_labor_hours_per_person??LABOR_HOURS_PER_PERSON,laborRate={};foodIds.forEach(foodId=>{const matching=ledger.flows.filter(flow=>flow.foodId===foodId),edible=matching.reduce((sum,flow)=>sum+flow.edible,0);laborRate[foodId]=edible?matching.reduce((sum,flow)=>sum+flow.labor,0)/edible:0;});
    foodIds.forEach(foodId=>{const row=Array(count).fill(0);variables.forEach((entry,index)=>{if(entry[1]===foodId)row[index]=1;});a.push(row);b.push(ledger.supply[foodId]);});
    speciesIds.forEach(speciesId=>{const species=ledger.catalog.species[speciesId];nutrients.forEach(nutrient=>{const requirement=settlementRequirement(species,nutrient);if(requirement<=0)return;const row=Array(count).fill(0);variables.forEach(([owner,foodId],index)=>{if(owner===speciesId)row[index]=-settlementFoodNutrient(ledger.catalog.foods[foodId],nutrient)*(species.food_digestibility[foodId]||0);});row[populationIndex]=requirement*mix[speciesId];a.push(row);b.push(0);});});
    const laborRow=Array(count).fill(0);variables.forEach(([,foodId],index)=>laborRow[index]=laborRate[foodId]||0);laborRow[populationIndex]=-laborCapacityPerPerson;a.push(laborRow);b.push(0);
    if(!a.length)return {population:0,allocation:{},unused:{},bindingNutrients:[],bindingFoods:[],activeLabor:0,laborCapacity:0,laborCapacityUtilization:null};const primaryObjective=Array(count).fill(0);primaryObjective[populationIndex]=1;const primary=simplexMaximize(a,b,primaryObjective),primaryPopulation=Math.max(0,primary.solution[populationIndex]),objective=Array(count).fill(0),potentialLabor=Math.max(ledger.labor,1);variables.forEach(([,foodId],index)=>objective[index]=-((laborRate[foodId]||0)/potentialLabor+.001/ledger.supply[foodId]));objective[populationIndex]=1e6;const secondary=simplexMaximize(a,b,objective),secondaryPopulation=Math.max(0,secondary.solution[populationIndex]),solved=Math.abs(secondaryPopulation-primaryPopulation)<=Math.max(1e-6,primaryPopulation*1e-9)?secondary:primary,population=Math.max(0,solved.solution[populationIndex]),allocation={};speciesIds.forEach(id=>allocation[id]={});variables.forEach(([speciesId,foodId],index)=>allocation[speciesId][foodId]=Math.max(0,solved.solution[index]));
    const unused={},bindingFoods=[];foodIds.forEach(foodId=>{const used=speciesIds.reduce((sum,id)=>sum+(allocation[id][foodId]||0),0);unused[foodId]=Math.max(0,ledger.supply[foodId]-used);if(unused[foodId]<1e-7)bindingFoods.push(foodId);});
    const bindingNutrients=[];speciesIds.forEach(speciesId=>{const species=ledger.catalog.species[speciesId];nutrients.forEach(nutrient=>{const requirement=settlementRequirement(species,nutrient);if(requirement<=0)return;const total=foodIds.reduce((sum,foodId)=>sum+(allocation[speciesId][foodId]||0)*(species.food_digestibility[foodId]||0)*settlementFoodNutrient(ledger.catalog.foods[foodId],nutrient),0),target=requirement*mix[speciesId]*population;if(Math.abs(total-target)<=Math.max(1e-7,Math.abs(target)*1e-8))bindingNutrients.push(`${speciesId}:${nutrient}`);});});
    const activeLabor=variables.reduce((sum,[speciesId,foodId])=>sum+(allocation[speciesId][foodId]||0)*(laborRate[foodId]||0),0),laborCapacity=population*laborCapacityPerPerson;
    return {population,allocation,unused,bindingNutrients,bindingFoods,speciesIds,activeLabor,laborCapacity,laborCapacityUtilization:laborCapacity?activeLabor/laborCapacity:null};
  }

  root.SettlementSolver = {evaluate: evaluateSettlementInBrowser, foodNutrient: settlementFoodNutrient,
    aquaticFlows, FISHERIES, LABOR_HOURS_PER_PERSON, maximizeProduction};
  if (typeof module !== "undefined") module.exports = root.SettlementSolver;
})(typeof window !== "undefined" ? window : globalThis);
